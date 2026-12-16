import { NextRequest, NextResponse } from 'next/server';
import { AccessToken, type AccessTokenOptions, type VideoGrant } from 'livekit-server-sdk';
import { RoomConfiguration } from '@livekit/protocol';
import { getBackendApiUrl, readSessionId } from '@/lib/server-session';

type ConnectionDetails = {
  serverUrl: string;
  roomName: string;
  participantName: string;
  participantToken: string;
};

export const revalidate = 0;

export async function POST(req: NextRequest) {
  try {
    const sessionId = readSessionId(req);
    if (!sessionId) {
      return NextResponse.json({ error: 'Authentication required' }, { status: 401 });
    }

    const sessionRes = await fetch(`${getBackendApiUrl()}/api/auth/session`, {
      method: 'GET',
      headers: { 'X-Session-Id': sessionId },
      cache: 'no-store',
    }).catch(() => null);

    if (!sessionRes || !sessionRes.ok) {
      return NextResponse.json({ error: 'Session expired or invalid' }, { status: 401 });
    }
    const activeSession = await sessionRes.json();

    const apiKey = process.env.LIVEKIT_API_KEY?.trim();
    const apiSecret = process.env.LIVEKIT_API_SECRET?.trim();
    const livekitUrl = process.env.LIVEKIT_URL?.trim();
    const agentName = process.env.AGENT_NAME?.trim();

    if (!livekitUrl || !apiKey || !apiSecret) {
      throw new Error('LiveKit server credentials are not configured');
    }

    const body = await req.json().catch(() => ({}));
    let roomConfig: RoomConfiguration | undefined;
    if (body?.room_config) {
      roomConfig = RoomConfiguration.fromJson(body.room_config, { ignoreUnknownFields: true });
    } else if (agentName) {
      roomConfig = RoomConfiguration.fromJson(
        { agents: [{ agentName }] },
        { ignoreUnknownFields: true }
      );
    }

    const participantName = activeSession.display_name || activeSession.subject_id || 'citizen';
    const participantIdentity =
      activeSession.phone_number ||
      activeSession.subject_id ||
      `voice_user_${Math.floor(Math.random() * 10_000)}`;
    const roomName = `disaster_hotline_${Math.floor(Math.random() * 100_000)}`;

    const participantToken = await createParticipantToken(
      apiKey,
      apiSecret,
      {
        identity: participantIdentity,
        name: participantName,
        metadata: JSON.stringify({
          user_id: activeSession.subject_id,
          role: activeSession.role,
          phone_number: activeSession.phone_number ?? null,
        }),
      },
      roomName,
      roomConfig
    );

    const data: ConnectionDetails = {
      serverUrl: livekitUrl,
      roomName,
      participantName,
      participantToken,
    };

    return NextResponse.json(data, {
      headers: { 'Cache-Control': 'no-store' },
    });
  } catch (error) {
    console.error('[api/token] error:', error);
    const message = error instanceof Error ? error.message : 'Token generation error';
    return NextResponse.json({ error: message }, { status: 500 });
  }
}

function createParticipantToken(
  apiKey: string,
  apiSecret: string,
  userInfo: AccessTokenOptions,
  roomName: string,
  roomConfig?: RoomConfiguration
): Promise<string> {
  const at = new AccessToken(apiKey, apiSecret, {
    ...userInfo,
    ttl: '15m',
  });
  const grant: VideoGrant = {
    room: roomName,
    roomJoin: true,
    canPublish: true,
    canPublishData: true,
    canSubscribe: true,
  };
  at.addGrant(grant);
  if (roomConfig) {
    at.roomConfig = roomConfig;
  }
  return at.toJwt();
}
