import { Link } from 'react-router-dom'
import type { Holding } from '../types'

export default function Inventory({ items }: { items: Holding[] | null }) {
  if (items === null) return <p>Loading stock…</p>
  if (items.length === 0) return <p>No stock on record for your organization.</p>
  return (
    <div className="table-wrap"><div className="table-wrap"><table>
      <thead>
        <tr><th>Batch</th><th>Medicine</th><th>Available</th><th>In transit</th><th>Damaged</th><th>Disputed</th><th>Status</th></tr>
      </thead>
      <tbody>
        {items.map((h) => (
          <tr key={h.batchId}>
            <td><Link to={`/history/${encodeURIComponent(h.batchId)}`}>{h.batchId}</Link></td>
            <td>{h.product ? `${h.product.medicineName} ${h.product.strength}` : '—'}</td>
            <td>{h.availableQty}</td>
            <td>{h.inTransitOutQty}</td>
            <td>{h.damagedQty}</td>
            <td>{h.disputedQty}</td>
            <td>{h.batch ? `${h.batch.status}, expires ${h.batch.expiryDate}` : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table></div></div>
  )
}
