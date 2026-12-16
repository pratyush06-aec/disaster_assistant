import { NextRequest, NextResponse } from 'next/server';
import { getBackendApiUrl, readSessionId } from '@/lib/server-session';

async function proxyRequest(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const targetPath = path.map(encodeURIComponent).join('/');
  const query = req.nextUrl.search;
  const targetUrl = `${getBackendApiUrl()}/api/${targetPath}${query}`;

  const headers = new Headers();
  const sessionId = readSessionId(req);
  if (sessionId) {
    headers.set('X-Session-Id', sessionId);
  }
  const contentType = req.headers.get('content-type');
  if (contentType) {
    headers.set('Content-Type', contentType);
  }

  try {
    const body = req.method === 'GET' || req.method === 'HEAD' ? undefined : await req.text();
    const backendRes = await fetch(targetUrl, {
      method: req.method,
      headers,
      body,
      cache: 'no-store',
    });
    const text = await backendRes.text();
    return new NextResponse(text, {
      status: backendRes.status,
      headers: {
        'Content-Type': backendRes.headers.get('content-type') || 'application/json',
        'Cache-Control': 'no-store',
      },
    });
  } catch {
    return NextResponse.json(
      { error: 'Control-room backend service is unreachable' },
      { status: 502 }
    );
  }
}

export async function GET(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, context);
}

export async function POST(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, context);
}

export async function PATCH(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, context);
}
