/** A fresh id for an idempotent request: the ledger refuses a second use of the same request id. */
export function newRequestId(prefix = 'ui'): string {
  const c = globalThis.crypto as Crypto | undefined
  const rnd = c?.randomUUID ? c.randomUUID() : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
  return `${prefix}-${rnd}`
}

/** SVG as an image source. Used in <img>, where scripts inside the SVG cannot run. */
export const svgDataUri = (svg: string) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`

/** Who a role may ship to (user-interface guidance only; the chaincode enforces the routes). */
export const RECIPIENTS: Record<string, { orgs: string[]; type: 'FORWARD' | 'RETURN' }> = {
  manufacturer: { orgs: ['WholesalerMSP', 'DistributorMSP'], type: 'FORWARD' },
  wholesaler: { orgs: ['DistributorMSP'], type: 'FORWARD' },
  distributor: { orgs: ['PharmacyMSP'], type: 'FORWARD' },
  pharmacy: { orgs: ['DistributorMSP'], type: 'RETURN' },
}
