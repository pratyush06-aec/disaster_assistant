'use client';

import { useEffect, useRef } from 'react';
import { gsap } from 'gsap';
import { useFrame } from '@react-three/fiber';
import type { HandModelHandle } from '@/components/scene/HandModel';

interface AnimationControllerProps {
  upperHandRef: React.RefObject<HandModelHandle | null>;
  lowerHandRef: React.RefObject<HandModelHandle | null>;
  reducedMotion: boolean;
}

/**
 * Deterministic 15-second seamless diagonal handshake loop driven by GSAP
 * (zero React state updates per frame):
 *  0–3s:  Separated diagonal resting float (upper-left & lower-right)
 *  3–7s:  Diagonal approach toward center with open-hand greeting extension
 *  7–11s: Delicate diagonal handshake clasp & gentle near-contact breathing
 * 11–15s: Smooth uncurl & diagonal return to exact initial state
 */
export function AnimationController({
  upperHandRef,
  lowerHandRef,
  reducedMotion,
}: AnimationControllerProps) {
  const animState = useRef({
    upperX: -0.76,
    upperY: 0.96,
    upperZ: 0.03,
    upperRotX: 0.08,
    upperRotY: -Math.PI * 0.34,
    upperRotZ: 0.56,
    upperCurl: 0.06,

    lowerX: 0.76,
    lowerY: -0.96,
    lowerZ: -0.03,
    lowerRotX: Math.PI - 0.1,
    lowerRotY: Math.PI * 0.66,
    lowerRotZ: -0.56,
    lowerCurl: 0.05,
  });

  useEffect(() => {
    const target = animState.current;
    // Reset cleanly to exact t=0 initial diagonal state
    target.upperX = -0.76;
    target.upperY = 0.96;
    target.upperZ = 0.03;
    target.upperRotX = 0.08;
    target.upperRotY = -Math.PI * 0.34;
    target.upperRotZ = 0.56;
    target.upperCurl = 0.06;

    target.lowerX = 0.76;
    target.lowerY = -0.96;
    target.lowerZ = -0.03;
    target.lowerRotX = Math.PI - 0.1;
    target.lowerRotY = Math.PI * 0.66;
    target.lowerRotZ = -0.56;
    target.lowerCurl = 0.05;

    if (reducedMotion) {
      // Static calm diagonal sculptural pose for reduced-motion preference
      target.upperX = -0.34;
      target.upperY = 0.46;
      target.lowerX = 0.34;
      target.lowerY = -0.46;
      return;
    }

    const tl = gsap.timeline({ repeat: -1 });

    // 0–3s: Separated diagonal sculptural float
    tl.to(
      target,
      {
        upperX: -0.72,
        upperY: 0.91,
        upperRotZ: 0.54,
        lowerX: 0.72,
        lowerY: -0.91,
        lowerRotZ: -0.54,
        duration: 3,
        ease: 'sine.inOut',
      },
      0
    );

    // 3–7s: Diagonal glide toward center & gentle finger opening for handshake
    tl.to(
      target,
      {
        upperX: -0.14,
        upperY: 0.18,
        upperZ: 0.04,
        upperRotX: 0.12,
        upperRotY: -Math.PI * 0.28,
        upperRotZ: 0.48,
        upperCurl: -0.08,
        lowerX: 0.14,
        lowerY: -0.18,
        lowerZ: -0.04,
        lowerRotX: Math.PI - 0.14,
        lowerRotY: Math.PI * 0.72,
        lowerRotZ: -0.48,
        lowerCurl: -0.07,
        duration: 4,
        ease: 'power1.inOut',
      },
      3
    );

    // 7–11s: Diagonal handshake clasp & subtle breathing grip
    tl.to(
      target,
      {
        upperX: -0.04,
        upperY: 0.06,
        upperZ: 0.03,
        upperRotY: -Math.PI * 0.24,
        upperRotZ: 0.44,
        upperCurl: 0.32,
        lowerX: 0.04,
        lowerY: -0.06,
        lowerZ: -0.03,
        lowerRotY: Math.PI * 0.76,
        lowerRotZ: -0.44,
        lowerCurl: 0.3,
        duration: 2,
        ease: 'sine.inOut',
      },
      7
    ).to(
      target,
      {
        upperX: -0.05,
        upperY: 0.08,
        upperCurl: 0.36,
        lowerX: 0.05,
        lowerY: -0.08,
        lowerCurl: 0.34,
        duration: 2,
        ease: 'sine.inOut',
      },
      9
    );

    // 11–15s: Seamless release & diagonal return to exact initial state
    tl.to(
      target,
      {
        upperX: -0.76,
        upperY: 0.96,
        upperZ: 0.03,
        upperRotX: 0.08,
        upperRotY: -Math.PI * 0.34,
        upperRotZ: 0.56,
        upperCurl: 0.06,
        lowerX: 0.76,
        lowerY: -0.96,
        lowerZ: -0.03,
        lowerRotX: Math.PI - 0.1,
        lowerRotY: Math.PI * 0.66,
        lowerRotZ: -0.56,
        lowerCurl: 0.05,
        duration: 4,
        ease: 'power1.inOut',
      },
      11
    );

    return () => {
      tl.kill();
    };
  }, [reducedMotion]);

  useFrame((state) => {
    const s = animState.current;
    const t = reducedMotion ? 0 : state.clock.getElapsedTime();
    const microFloat = Math.sin(t * ((2 * Math.PI) / 15)) * 0.015;

    if (upperHandRef.current?.group) {
      upperHandRef.current.group.position.set(s.upperX, s.upperY + microFloat, s.upperZ);
      upperHandRef.current.group.rotation.set(s.upperRotX, s.upperRotY, s.upperRotZ);
      upperHandRef.current.setFingerCurl(s.upperCurl);
    }

    if (lowerHandRef.current?.group) {
      lowerHandRef.current.group.position.set(s.lowerX, s.lowerY - microFloat, s.lowerZ);
      lowerHandRef.current.group.rotation.set(s.lowerRotX, s.lowerRotY, s.lowerRotZ);
      lowerHandRef.current.setFingerCurl(s.lowerCurl);
    }
  });

  return null;
}
