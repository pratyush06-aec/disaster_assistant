'use client';

import React, { useMemo } from 'react';
import * as THREE from 'three';
import { useTexture } from '@react-three/drei';

export const STONE_TEXTURE_PATHS = {
  map: '/textures/stone/plaster_stone_wall_01_diff_4k.webp',
  normalMap: '/textures/stone/plaster_stone_wall_01_nor_gl_4k.webp',
  roughnessMap: '/textures/stone/plaster_stone_wall_01_rough_4k.webp',
  displacementMap: '/textures/stone/plaster_stone_wall_01_disp_4k.webp',
  aoMap: '/textures/stone/plaster_stone_wall_01_ao_4k.webp',
} as const;

interface StoneMaterialProps {
  materialRef?: React.Ref<THREE.MeshPhysicalMaterial>;
  repeat?: [number, number];
}

export function StoneMaterial({ materialRef, repeat = [1.8, 1.8] }: StoneMaterialProps) {
  const textures = useTexture({
    map: STONE_TEXTURE_PATHS.map,
    normalMap: STONE_TEXTURE_PATHS.normalMap,
    roughnessMap: STONE_TEXTURE_PATHS.roughnessMap,
    displacementMap: STONE_TEXTURE_PATHS.displacementMap,
    aoMap: STONE_TEXTURE_PATHS.aoMap,
  });

  const [repX, repY] = repeat;

  // Configure color spaces and wrapping synchronously before initial WebGL upload.
  useMemo(() => {
    textures.map.colorSpace = THREE.SRGBColorSpace;
    textures.normalMap.colorSpace = THREE.NoColorSpace;
    textures.roughnessMap.colorSpace = THREE.NoColorSpace;
    textures.displacementMap.colorSpace = THREE.NoColorSpace;
    textures.aoMap.colorSpace = THREE.NoColorSpace;

    const allMaps = [
      textures.map,
      textures.normalMap,
      textures.roughnessMap,
      textures.displacementMap,
      textures.aoMap,
    ];
    for (const tex of allMaps) {
      tex.wrapS = THREE.RepeatWrapping;
      tex.wrapT = THREE.RepeatWrapping;
      tex.repeat.set(repX, repY);
      tex.anisotropy = 4;
      tex.needsUpdate = true;
    }
  }, [textures, repX, repY]);

  return (
    <meshPhysicalMaterial
      ref={materialRef}
      {...textures}
      color="#e2dfd7"
      roughness={0.95}
      metalness={0}
      normalMapType={THREE.TangentSpaceNormalMap}
      normalScale={new THREE.Vector2(0.65, 0.65)}
      aoMapIntensity={0.85}
      displacementScale={0.0016}
      displacementBias={-0.0008}
      clearcoat={0}
      sheen={0.05}
    />
  );
}
