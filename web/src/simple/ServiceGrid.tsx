import type { SimpleService } from '../types'
import { plainName } from './glossary'

/** Green = normal, yellow = unusual, red = the root cause. Brightness = how unusual for that service. */
export function ServiceGrid({ services, obvious }: { services: SimpleService[]; obvious: string }) {
  const max = Math.max(...services.map((s) => s.score), 1e-9)
  const order = { root: 0, unusual: 1, normal: 2 }
  const sorted = [...services].sort((a, b) => order[a.status] - order[b.status] || b.score - a.score)
  return (
    <div className="tiles-grid" role="list">
      {sorted.map((s) => {
        const strength = Math.log10(1 + s.score) / Math.log10(1 + max)
        const glow = s.status === 'normal' ? 0.35 : 0.45 + 0.55 * strength
        return (
          <div key={s.service} role="listitem" className={`svc svc-${s.status}`} style={{ ['--glow' as string]: glow }}
            title={`${s.service}: ${s.status === 'normal' ? 'behaving normally' : s.status === 'root' ? 'root cause' : 'behaving unusually'}`}>
            <span className="svc-name">{plainName(s.service)}</span>
            {s.service === obvious && <span className="svc-flag">obvious suspect</span>}
          </div>
        )
      })}
    </div>
  )
}
