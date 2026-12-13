/**
 * Deterministic fallback responses when running the frontend in offline mock mode
 * (`npm run dev:mock` or when the FastAPI backend is unreachable).
 */

export async function mockRequest(
  _method: string,
  path: string,
  _body?: unknown,
): Promise<unknown> {
  if (path.includes('/health')) {
    return { status: 'healthy', version: '0.2.0-mock' };
  }
  if (path.includes('/agents')) {
    return {
      agents: [
        {
          name: 'supervisor-agent',
          description: 'Task decomposition and specialist routing',
          operations: ['decompose'],
          status: 'healthy',
        },
        {
          name: 'hardware-engineering-agent',
          description: 'Inventory, thermal/ECC telemetry, firmware/driver compatibility',
          operations: ['fleet_summary', 'query_inventory', 'check_firmware', 'check_drivers'],
          status: 'healthy',
        },
      ],
    };
  }
  if (path.includes('/audit')) {
    return { entries: [] };
  }
  return { status: 'ok', mock: true, path };
}
