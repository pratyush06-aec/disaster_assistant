import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const frontendRoot = path.resolve(import.meta.dirname, '..');

function readRel(relPath) {
  return fs.readFileSync(path.join(frontendRoot, relPath), 'utf8');
}

test('VerifiedMap enforces HUMAN_VERIFIED-only plotting and XSS-safe tooltips', () => {
  const src = readRel('components/control-room/VerifiedMap.tsx');
  assert.match(src, /inc\.location_status === 'HUMAN_VERIFIED'/);
  assert.equal(src.includes('dangerouslySetInnerHTML'), false);
  assert.equal(src.includes('innerHTML'), false);
});

test('Token route requires valid server-side session-id before minting JWT', () => {
  const src = readRel('app/api/token/route.ts');
  assert.match(src, /readSessionId\(req\)/);
  assert.match(src, /\/api\/auth\/session/);
  assert.match(src, /status:\s*401/);
});

test('Phase 8 UI files honor ibelick/emilkowalski safety & accessibility rules', () => {
  const uiFiles = [
    'components/control-room/ControlRoomShell.tsx',
    'components/control-room/AdminControlRoom.tsx',
    'components/control-room/IncidentDetailPanel.tsx',
    'components/user-portal/UserDashboard.tsx',
    'components/auth/LoginGate.tsx',
  ];

  for (const file of uiFiles) {
    const src = readRel(file);
    assert.equal(src.includes('h-screen'), false, `${file} must use h-dvh instead of h-screen`);
    assert.equal(src.includes('dangerouslySetInnerHTML'), false, `${file} must avoid raw HTML`);
    assert.equal(src.includes('AIza'), false, `${file} must contain no API keys`);
    assert.equal(src.includes('gsk_'), false, `${file} must contain no API keys`);
  }

  const i18n = readRel('lib/i18n.ts');
  assert.match(i18n, /decision-support prototype, not a real emergency service/);
  assert.match(i18n, /हिन्दी|आपदा प्रतिक्रिया/);
  assert.match(i18n, /দুর্যোগ সাড়া/);
});
