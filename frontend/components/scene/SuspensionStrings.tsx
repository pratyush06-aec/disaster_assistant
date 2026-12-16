'use client';

import React, { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { useFrame } from '@react-three/fiber';
import type { HandModelHandle } from '@/components/scene/HandModel';

interface SuspensionStringsProps {
  upperHandRef: React.RefObject<HandModelHandle | null>;
  lowerHandRef: React.RefObject<HandModelHandle | null>;
}

const SEGMENTS = 18;

function createThreadGeometry(): THREE.BufferGeometry {
  const geom = new THREE.BufferGeometry();
  const positions = new Float32Array((SEGMENTS + 1) * 3);
  geom.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  return geom;
}

function updateThreadCurve(
  geom: THREE.BufferGeometry,
  start: THREE.Vector3,
  end: THREE.Vector3,
  swayX: number,
  swayZ: number
) {
  const pos = geom.getAttribute('position') as THREE.BufferAttribute;
  for (let i = 0; i <= SEGMENTS; i++) {
    const t = i / SEGMENTS;
    // Slight parabolic bow in the middle for natural tension lag.
    const sag = Math.sin(t * Math.PI);
    const x = THREE.MathUtils.lerp(start.x, end.x, t) + swayX * sag;
    const y = THREE.MathUtils.lerp(start.y, end.y, t);
    const z = THREE.MathUtils.lerp(start.z, end.z, t) + swayZ * sag;
    pos.setXYZ(i, x, y, z);
  }
  pos.needsUpdate = true;
}

export function SuspensionStrings({ upperHandRef, lowerHandRef }: SuspensionStringsProps) {
  const material = useMemo(
    () =>
      new THREE.LineBasicMaterial({
        color: '#6e6a62',
        transparent: true,
        opacity: 0.62,
      }),
    []
  );

  const threads = useMemo(
    () => ({
      upperWristGeom: createThreadGeometry(),
      upperKnuckleGeom: createThreadGeometry(),
      lowerWristGeom: createThreadGeometry(),
      lowerKnuckleGeom: createThreadGeometry(),
    }),
    []
  );

  const objects = useMemo(
    () => ({
      upperWristLine: new THREE.Line(threads.upperWristGeom, material),
      upperKnuckleLine: new THREE.Line(threads.upperKnuckleGeom, material),
      lowerWristLine: new THREE.Line(threads.lowerWristGeom, material),
      lowerKnuckleLine: new THREE.Line(threads.lowerKnuckleGeom, material),
    }),
    [threads, material]
  );

  const vectorsRef = useRef({
    uWrist: new THREE.Vector3(-0.72, 1.15, 0.03),
    uKnuckle: new THREE.Vector3(-0.54, 0.72, 0.03),
    lWrist: new THREE.Vector3(0.72, -1.15, -0.03),
    lKnuckle: new THREE.Vector3(0.54, -0.72, -0.03),
    uTopA: new THREE.Vector3(-0.82, 4.6, -0.08),
    uTopB: new THREE.Vector3(-0.42, 4.6, 0.06),
    lBotA: new THREE.Vector3(0.82, -4.6, 0.08),
    lBotB: new THREE.Vector3(0.42, -4.6, -0.06),
  });

  useEffect(() => {
    Object.values(objects).forEach((line) => {
      line.frustumCulled = false;
    });
    return () => {
      material.dispose();
      Object.values(threads).forEach((g) => g.dispose());
    };
  }, [material, objects, threads]);

  useFrame((state) => {
    const t = state.clock.getElapsedTime();
    const v = vectorsRef.current;

    upperHandRef.current?.getStringAnchors(v.uWrist, v.uKnuckle);
    lowerHandRef.current?.getStringAnchors(v.lWrist, v.lKnuckle);

    const swayA = Math.sin(t * 0.9) * 0.014;
    const swayB = Math.cos(t * 0.7) * 0.011;

    updateThreadCurve(threads.upperWristGeom, v.uWrist, v.uTopA, swayA, swayB);
    updateThreadCurve(threads.upperKnuckleGeom, v.uKnuckle, v.uTopB, -swayB * 0.7, swayA * 0.7);
    updateThreadCurve(threads.lowerWristGeom, v.lWrist, v.lBotA, -swayA, -swayB);
    updateThreadCurve(threads.lowerKnuckleGeom, v.lKnuckle, v.lBotB, swayB * 0.7, -swayA * 0.7);
  });

  return (
    <group>
      <primitive object={objects.upperWristLine} />
      <primitive object={objects.upperKnuckleLine} />
      <primitive object={objects.lowerWristLine} />
      <primitive object={objects.lowerKnuckleLine} />
    </group>
  );
}
