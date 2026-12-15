/** Only a deployment-controlled service may receive the internal credential.
 * Probe with a public fixture in the gateway, never the user's prompt. */
export async function hostedSearchAvailable(
  provider: string | null | undefined,
  model?: string | null,
): Promise<boolean> {
  if (!provider || !model) {
    return false;
  }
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
