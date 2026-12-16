import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const root = process.cwd();

function read(relPath) {
  return fs.readFileSync(path.join(root, relPath), 'utf8');
}

test('next.config.ts sets hardened HTTP security headers while allowing same-origin /disaster.html frame', () => {
  const src = read('next.config.ts');
  assert.match(src, /X-Content-Type-Options/);
  assert.match(src, /nosniff/);
  assert.match(src, /X-Frame-Options/);
  assert.match(src, /DENY/);
  assert.match(src, /SAMEORIGIN/);
  assert.match(src, /\/disaster\.html/);
  assert.match(src, /Permissions-Policy/);
  assert.match(src, /microphone=\(self\)/);
});

test('UserDashboard supports Call Me phone callback trigger safely and accessibly', () => {
  const src = read('components/user-portal/UserDashboard.tsx');
  assert.doesNotMatch(src, /dangerouslySetInnerHTML/);
  assert.doesNotMatch(src, /\bh-screen\b/);
  assert.match(src, /\/api\/control-room\/outbound-call/);
  assert.match(src, /type="tel"/);
  assert.match(src, /aria-label=\{t\.callPhoneBtn\}/);
  const i18n = read('lib/i18n.ts');
  assert.match(i18n, /callPhoneBtn:\s*'Call Me'/);
});

test('FireflyParticles defines module-level init callback for ParticlesProvider stability', () => {
  const src = read('components/agents-ui/firefly-particles.tsx');
  const fnIdx = src.indexOf('export function FireflyParticles');
  const initIdx = src.indexOf('const initParticles');
  assert.ok(
    initIdx !== -1 && initIdx < fnIdx,
    'initParticles must be declared above FireflyParticles'
  );
  assert.match(src, /<ParticlesProvider init=\{initParticles\}>/);
});

test('LoginGate renders cloned disaster.html globe background, Sign In heading only, no language icon, and one-shot cookie footer', () => {
  const gate = read('components/auth/LoginGate.tsx');
  assert.doesNotMatch(
    gate,
    /login-phone-user|t\.phoneLabel|Languages|userLoginSubtitle|adminLoginSubtitle/
  );
  assert.match(gate, /src="\/disaster\.html"/);
  assert.match(gate, /type="password"/);
  assert.match(gate, /LANG_OPTIONS/);
  assert.match(gate, /fixed inset-x-4 bottom-4/);
  assert.match(gate, /cookiePopupOpen &&/);
  assert.doesNotMatch(gate, /setCookiePopupOpen\(true\)/);
  const route = read('app/api/auth/login/route.ts');
  assert.match(route, /acceptCookie/);
  assert.match(route, /clearSessionCookie/);
});

test('ControlRoomShell omits navbar before login, hides 8h text, and provides circular profile dropdown on right', () => {
  const shell = read('components/control-room/ControlRoomShell.tsx');
  assert.doesNotMatch(
    shell,
    /sticky top-0|sessionActive|cookieTabOnlyBadge|t\.citizenPortal|t\.controlRoom|href="\/dashboard"/
  );
  assert.match(shell, /\{session && \(/);
  assert.match(shell, /rounded-full/);
  assert.match(shell, /DropdownMenu\.Trigger/);
  assert.match(shell, /displayName/);
  assert.match(shell, /t\.signOut/);
  assert.match(shell, /aria-label=\{t\.dismissWarning\}/);
});

test('SuspendedHandsScene assets, StoneMaterial color spaces, uv2, GSAP 15s timeline, and dashboard integration exist', () => {
  const stoneFiles = [
    'plaster_stone_wall_01_diff_4k.webp',
    'plaster_stone_wall_01_nor_gl_4k.webp',
    'plaster_stone_wall_01_rough_4k.webp',
    'plaster_stone_wall_01_disp_4k.webp',
    'plaster_stone_wall_01_ao_4k.webp',
  ];
  for (const fname of stoneFiles) {
    assert.ok(fs.existsSync(path.join(root, 'public/textures/stone', fname)), `Missing ${fname}`);
  }
  assert.ok(fs.existsSync(path.join(root, 'public/models/hands/left.glb')));
  assert.ok(fs.existsSync(path.join(root, 'public/models/hands/right.glb')));

  const stoneMat = read('components/scene/StoneMaterial.tsx');
  assert.match(stoneMat, /SRGBColorSpace/);
  assert.match(stoneMat, /NoColorSpace/);
  assert.match(stoneMat, /#e2dfd7/);

  const hand = read('components/scene/HandModel.tsx');
  assert.match(hand, /'uv2'/);
  assert.match(hand, /dispose\(\)/);

  const anim = read('components/scene/AnimationController.tsx');
  assert.match(anim, /gsap\.timeline/);
  assert.match(anim, /duration:\s*3/);
  assert.match(anim, /duration:\s*4/);

  const shell = read('components/control-room/ControlRoomShell.tsx');
  assert.match(shell, /SuspendedHandsScene/);
  assert.match(shell, /ssr:\s*false/);
});

test('Site theme tokens and scene lighting align with Disaster Earth globe palette', () => {
  const globals = read('styles/globals.css');
  assert.match(globals, /#050000/);
  assert.match(globals, /#bc0b0b/);
  assert.match(globals, /#ff4d4d/);
  assert.match(globals, /#88ccff/);

  const appConfig = read('app-config.ts');
  assert.match(appConfig, /#bc0b0b/);
  assert.match(appConfig, /#ff4d4d/);

  const scene = read('components/scene/SuspendedHandsScene.tsx');
  assert.match(scene, /#88ccff/);
  assert.match(scene, /#ff4d4d/);
});
