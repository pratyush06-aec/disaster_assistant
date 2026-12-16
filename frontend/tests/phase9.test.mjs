import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();

function read(relPath) {
  return fs.readFileSync(path.join(root, relPath), 'utf8');
}

test('SimulateNightPanel exposes replay controls, SIMULATED badges, and XSS-safe output', () => {
  const src = read('components/control-room/SimulateNightPanel.tsx');
  assert.doesNotMatch(src, /dangerouslySetInnerHTML/);
  assert.match(src, /\/api\/control-room\/simulation\/dataset/);
  assert.match(src, /\/api\/control-room\/simulation\/step/);
  assert.match(src, /\/api\/control-room\/simulation\/reset/);
  assert.match(src, /t\.startSimulation/);
  assert.match(src, /t\.pauseSimulation/);
  assert.match(src, /t\.resumeSimulation/);
  assert.match(src, /t\.replaySpeed/);
  assert.match(src, /t\.simulatedTag/);
  assert.match(src, /Suggested \(not dispatched\)/);
});

test('TrustPanel loads real evaluation results without fabricating hardcoded percentages', () => {
  const src = read('components/control-room/TrustPanel.tsx');
  assert.doesNotMatch(src, /dangerouslySetInnerHTML/);
  assert.match(src, /\/api\/control-room\/evaluation\/latest/);
  assert.match(src, /\/api\/control-room\/evaluation\/run/);
  assert.match(src, /t\.evaluationEmpty/);
  assert.match(src, /t\.mistakeBreakdown/);
  assert.match(src, /t\.metricDefinitions/);
  assert.match(src, /tabular-nums/);
});
