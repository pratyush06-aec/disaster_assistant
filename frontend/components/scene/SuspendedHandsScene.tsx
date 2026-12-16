'use client';

import React, { Component, Suspense, useEffect, useRef, useState } from 'react';
import { Canvas } from '@react-three/fiber';
import { AnimationController } from '@/components/scene/AnimationController';
import { HAND_MODEL_PATHS, HandModel, type HandModelHandle } from '@/components/scene/HandModel';
import { SuspensionStrings } from '@/components/scene/SuspensionStrings';

interface SceneErrorBoundaryState {
  hasError: boolean;
}

class SceneErrorBoundary extends Component<{ children: React.ReactNode }, SceneErrorBoundaryState> {
  state: SceneErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): SceneErrorBoundaryState {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return null;
    }
    return this.props.children;
  }
}

function SuspendedHandsRig({ reducedMotion }: { reducedMotion: boolean }) {
  const upperHandRef = useRef<HandModelHandle>(null);
  const lowerHandRef = useRef<HandModelHandle>(null);

  return (
    <>
      <HandModel role="upper" ref={upperHandRef} />
      <HandModel role="lower" ref={lowerHandRef} />
      <SuspensionStrings upperHandRef={upperHandRef} lowerHandRef={lowerHandRef} />
      <AnimationController
        upperHandRef={upperHandRef}
        lowerHandRef={lowerHandRef}
        reducedMotion={reducedMotion}
      />
    </>
  );
}

interface SuspendedHandsSceneProps {
  className?: string;
}

export function SuspendedHandsScene({ className = '' }: SuspendedHandsSceneProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [isVisible, setIsVisible] = useState(true);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener('change', onChange);

    const handleVisibility = () => {
      setIsVisible(document.visibilityState === 'visible');
    };
    document.addEventListener('visibilitychange', handleVisibility);

    let observer: IntersectionObserver | null = null;
    if (containerRef.current && typeof IntersectionObserver !== 'undefined') {
      observer = new IntersectionObserver(
        (entries) => {
          const entry = entries[0];
          if (entry) {
            setIsVisible(entry.isIntersecting && document.visibilityState === 'visible');
          }
        },
        { threshold: 0.05 }
      );
      observer.observe(containerRef.current);
    }

    return () => {
      mq.removeEventListener('change', onChange);
      document.removeEventListener('visibilitychange', handleVisibility);
      observer?.disconnect();
    };
  }, []);

  // Preload local GLTF hands gently on mount.
  useEffect(() => {
    void Promise.all([
      fetch(HAND_MODEL_PATHS.upper, { cache: 'force-cache' }),
      fetch(HAND_MODEL_PATHS.lower, { cache: 'force-cache' }),
    ]).catch(() => undefined);
  }, []);

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className={`pointer-events-none relative h-full w-full overflow-hidden select-none ${className}`}
      style={{
        background:
          'radial-gradient(circle at 50% 45%, rgba(30, 8, 8, 0.92) 0%, rgba(12, 3, 3, 0.96) 55%, rgba(5, 0, 0, 1) 100%)',
      }}
    >
      <SceneErrorBoundary>
        <Canvas
          shadows
          dpr={[1, 2]}
          frameloop={isVisible && !reducedMotion ? 'always' : 'demand'}
          camera={{ position: [0, 0, 4.4], fov: 35, near: 0.1, far: 30 }}
          gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
        >
          {/* Studio key light + icy storm fill (#88ccff) + crimson rim (#ff4d4d) echoing globe palette */}
          <ambientLight intensity={0.85} color="#f7f1ee" />
          <directionalLight
            position={[2.6, 3.8, 3.4]}
            intensity={1.75}
            color="#ffffff"
            castShadow
            shadow-mapSize-width={1024}
            shadow-mapSize-height={1024}
            shadow-bias={-0.0005}
          />
          <directionalLight position={[-3.2, -1.6, 2.2]} intensity={0.85} color="#88ccff" />
          <directionalLight position={[0.4, 2.4, -3.0]} intensity={0.7} color="#ff4d4d" />

          <Suspense fallback={null}>
            <SuspendedHandsRig reducedMotion={reducedMotion} />
          </Suspense>
        </Canvas>
      </SceneErrorBoundary>
    </div>
  );
}

export default SuspendedHandsScene;
