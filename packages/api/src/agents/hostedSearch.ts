const incompatibleUntil = new Map<string, number>();

/** Do not replay a turn that might already have produced side effects. */
export function noteSearchRejection(
  agent: { endpoint?: string; model?: string; model_parameters?: { useResponsesApi?: boolean } },
  error: unknown,
): void {
  if (
    !agent?.endpoint ||
    agent.endpoint !== process.env.LC_DISCOVERY_ENDPOINT ||
    !agent.model ||
    agent.model_parameters?.useResponsesApi !== true ||
    !(error instanceof Error)
  ) {
    return;
  }
  const status = 'status' in error ? Number(error.status) : 0;
  if (
    [400, 404, 422].includes(status) &&
    /web_search|\/responses\b|responses api/i.test(error.message) &&
    /unsupported|not supported|does not support|unknown tool|not found|invalid tool|unrecognized/i.test(
      error.message,
    )
  ) {
    incompatibleUntil.set(`${agent.endpoint}/${agent.model}`, Date.now() + 15 * 60_000);
  }
}

/** Only a deployment-controlled service may receive the internal credential.
 * Probe with a public fixture in the gateway, never the user's prompt. */
export async function hostedSearchAvailable(
  provider: string | null | undefined,
  model?: string | null,
): Promise<boolean> {
  if (!provider || !model) {
    return false;
  }
  const route = `${provider}/${model}`;
  const until = incompatibleUntil.get(route);
  if (until != null && until > Date.now()) {
    return false;
  }
  incompatibleUntil.delete(route);
  const staticRoute = process.env.LC_NATIVE_SEARCH_MODELS?.split(',').some(
    (route) => route.trim() === `${provider}/${model}`,
  );
  const url = process.env.LC_RESEARCH_URL;
  const token = process.env.SEARCH_SERVICE_TOKEN;
  if (
    provider !== process.env.LC_DISCOVERY_ENDPOINT ||
    process.env.LC_RESEARCH_GATEWAY !== 'true' ||
    url !== 'http://lc-discovery:8090' ||
    !token
  ) {
    return staticRoute === true;
  }
  try {
    const response = await fetch(`${url}/capabilities`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-API-Key': token },
      body: JSON.stringify({ model }),
      signal: AbortSignal.timeout(800),
      redirect: 'error',
    });
    if (!response.ok) {
      return false;
    }
    const result = (await response.json()) as { native?: boolean };
    return result.native === true;
  } catch {
    return false;
  }
}
