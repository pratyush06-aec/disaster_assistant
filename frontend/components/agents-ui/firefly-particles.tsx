'use client';

import type { Engine } from '@tsparticles/engine';
import { loadFireflyPreset } from '@tsparticles/preset-firefly';
import { Particles, ParticlesProvider } from '@tsparticles/react';

// Keep init referentially stable across React StrictMode remounts & app lifecycle.
const initParticles = async (engine: Engine) => {
  await loadFireflyPreset(engine);
};

export function FireflyParticles() {
  return (
    <div className="pointer-events-none absolute inset-0 z-10 h-full w-full">
      <ParticlesProvider init={initParticles}>
        <Particles
          id="tsparticles"
          options={{
            preset: 'firefly',
            fullScreen: { enable: false },
            background: {
              color: 'transparent',
            },
            particles: {
              color: {
                value: '#ffcc00', // A subtle warm color matching the orangish-yellow brand
              },
            },
          }}
          className="h-full w-full opacity-60"
        />
      </ParticlesProvider>
    </div>
  );
}
