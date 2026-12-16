'use client';

import React, { useCallback, useEffect, useImperativeHandle, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js';
import { useGLTF } from '@react-three/drei';
import { StoneMaterial } from '@/components/scene/StoneMaterial';

export const HAND_MODEL_PATHS = {
  upper: '/models/hands/right.glb',
  lower: '/models/hands/left.glb',
} as const;

const FINGER_CHAINS = [
  ['thumb-metacarpal', 'thumb-phalanx-proximal', 'thumb-phalanx-distal', 'thumb-tip'],
  [
    'index-finger-metacarpal',
    'index-finger-phalanx-proximal',
    'index-finger-phalanx-intermediate',
    'index-finger-phalanx-distal',
    'index-finger-tip',
  ],
  [
    'middle-finger-metacarpal',
    'middle-finger-phalanx-proximal',
    'middle-finger-phalanx-intermediate',
    'middle-finger-phalanx-distal',
    'middle-finger-tip',
  ],
  [
    'ring-finger-metacarpal',
    'ring-finger-phalanx-proximal',
    'ring-finger-phalanx-intermediate',
    'ring-finger-phalanx-distal',
    'ring-finger-tip',
  ],
  [
    'pinky-finger-metacarpal',
    'pinky-finger-phalanx-proximal',
    'pinky-finger-phalanx-intermediate',
    'pinky-finger-phalanx-distal',
    'pinky-finger-tip',
  ],
] as const;

interface CachedJoint {
  node: THREE.Object3D;
  restPos: THREE.Vector3;
  restQuat: THREE.Quaternion;
}

export interface HandModelHandle {
  group: THREE.Group | null;
  setFingerCurl: (curlRadians: number) => void;
  getStringAnchors: (outWrist: THREE.Vector3, outKnuckle: THREE.Vector3) => void;
}

interface HandModelProps {
  role: 'upper' | 'lower';
  ref?: React.Ref<HandModelHandle>;
}

const _tmpVec = new THREE.Vector3();
const _tmpPivot = new THREE.Vector3();
const _tmpAxis = new THREE.Vector3();
const _tmpQuat = new THREE.Quaternion();

export function HandModel({ role, ref }: HandModelProps) {
  const modelUrl = HAND_MODEL_PATHS[role];
  const gltf = useGLTF(modelUrl);
  const groupRef = useRef<THREE.Group>(null);

  const { clonedRoot, joints, wristNode, middleMcpNode } = useMemo(() => {
    const root = cloneSkinned(gltf.scene);
    const jointMap = new Map<string, CachedJoint>();

    root.traverse((obj) => {
      if ((obj as THREE.SkinnedMesh).isSkinnedMesh || (obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        mesh.frustumCulled = false;

        // Clone geometry locally and provide uv2 for AO map requirement.
        const geom = mesh.geometry.clone();
        const uvAttr = geom.getAttribute('uv');
        if (uvAttr && !geom.getAttribute('uv2')) {
          geom.setAttribute('uv2', uvAttr);
        }
        mesh.geometry = geom;
      }
      if (obj.name) {
        jointMap.set(obj.name, {
          node: obj,
          restPos: obj.position.clone(),
          restQuat: obj.quaternion.clone(),
        });
      }
    });

    return {
      clonedRoot: root,
      joints: jointMap,
      wristNode: jointMap.get('wrist')?.node ?? null,
      middleMcpNode: jointMap.get('middle-finger-phalanx-proximal')?.node ?? null,
    };
  }, [gltf.scene]);

  const attachStoneMaterial = useCallback(
    (mat: THREE.MeshPhysicalMaterial | null) => {
      if (!mat) return;
      clonedRoot.traverse((obj) => {
        if ((obj as THREE.Mesh).isMesh || (obj as THREE.SkinnedMesh).isSkinnedMesh) {
          (obj as THREE.Mesh).material = mat;
        }
      });
    },
    [clonedRoot]
  );

  useEffect(() => {
    return () => {
      clonedRoot.traverse((obj) => {
        if ((obj as THREE.Mesh).isMesh || (obj as THREE.SkinnedMesh).isSkinnedMesh) {
          (obj as THREE.Mesh).geometry.dispose();
        }
      });
    };
  }, [clonedRoot]);

  useImperativeHandle(
    ref,
    () => ({
      get group() {
        return groupRef.current;
      },
      setFingerCurl(curlRadians: number) {
        // Apply smooth forward-kinematics articulation across sibling WebXR joint nodes.
        const palmRight = _tmpAxis.set(1, 0, 0);
        if (role === 'lower') {
          palmRight.set(-1, 0, 0);
        }
        palmRight.normalize();

        for (let f = 0; f < FINGER_CHAINS.length; f++) {
          const chain = FINGER_CHAINS[f];
          const weight = f === 0 ? 0.45 : 0.85 + f * 0.08;
          const pivotEntry = joints.get(chain[1]);
          if (!pivotEntry) continue;
          _tmpPivot.copy(pivotEntry.restPos);

          for (let j = 1; j < chain.length; j++) {
            const entry = joints.get(chain[j]);
            if (!entry) continue;
            const stageAngle = curlRadians * weight * (0.45 + j * 0.22);
            _tmpQuat.setFromAxisAngle(palmRight, stageAngle);

            _tmpVec.copy(entry.restPos).sub(_tmpPivot).applyQuaternion(_tmpQuat).add(_tmpPivot);
            entry.node.position.copy(_tmpVec);
            entry.node.quaternion.copy(_tmpQuat).multiply(entry.restQuat);
          }
        }
      },
      getStringAnchors(outWrist: THREE.Vector3, outKnuckle: THREE.Vector3) {
        if (wristNode) {
          wristNode.getWorldPosition(outWrist);
        } else if (groupRef.current) {
          groupRef.current.getWorldPosition(outWrist);
        }
        if (middleMcpNode) {
          middleMcpNode.getWorldPosition(outKnuckle);
        } else {
          outKnuckle.copy(outWrist);
        }
      },
    }),
    [joints, middleMcpNode, role, wristNode]
  );

  // Diagonal base orientations: Upper hangs down-right from upper-left, Lower reaches up-left from lower-right.
  const initialRotation: [number, number, number] =
    role === 'upper' ? [0.08, -Math.PI * 0.34, 0.56] : [Math.PI - 0.1, Math.PI * 0.66, -0.56];

  return (
    <group ref={groupRef} scale={6.8} rotation={initialRotation}>
      <primitive object={clonedRoot} />
      {/* Hidden proxy mesh mounts declarative StoneMaterial and binds it onto cloned SkinnedMesh */}
      <mesh visible={false}>
        <bufferGeometry />
        <StoneMaterial materialRef={attachStoneMaterial} repeat={[1.8, 1.8]} />
      </mesh>
    </group>
  );
}
