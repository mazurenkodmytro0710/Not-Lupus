import { useMemo } from 'react'
import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { Investigation } from '../types'

/** Longest-path layering (callers left, callees right); cycles are cut by a visited set. */
function layout(ids: string[], edges: { source: string; target: string }[]) {
  const out = new Map<string, string[]>(ids.map((i) => [i, []]))
  const indeg = new Map<string, number>(ids.map((i) => [i, 0]))
  edges.forEach((e) => { out.get(e.source)?.push(e.target); indeg.set(e.target, (indeg.get(e.target) ?? 0) + 1) })
  const depth = new Map<string, number>()
  const roots = ids.filter((i) => (indeg.get(i) ?? 0) === 0)
  const visit = (n: string, d: number, seen: Set<string>) => {
    if (seen.has(n) || (depth.get(n) ?? -1) >= d) return
    depth.set(n, d)
    const next = new Set(seen).add(n)
    out.get(n)?.forEach((m) => visit(m, d + 1, next))
  }
  ;(roots.length ? roots : ids.slice(0, 1)).forEach((r) => visit(r, 0, new Set()))
  ids.forEach((i) => { if (!depth.has(i)) depth.set(i, 0) })
  const layers = new Map<number, string[]>()
  ids.forEach((i) => { const d = depth.get(i)!; layers.set(d, [...(layers.get(d) ?? []), i]) })
  const pos = new Map<string, { x: number; y: number }>()
  layers.forEach((col, d) => col.sort().forEach((i, k) => pos.set(i, { x: d * 260, y: k * 74 - (col.length * 74) / 2 })))
  return pos
}

export function DepGraph({ inv, onlyDegradedContext = false }: { inv: Investigation; onlyDegradedContext?: boolean }) {
  const { nodes, edges } = useMemo(() => {
    const g = inv.graph
    let keepEdges = g.edges
    if (onlyDegradedContext && g.edges.length > 40) {
      const focus = new Set([inv.diagnosis.root_cause, inv.obvious_suspect.service])
      keepEdges = g.edges.filter((e) => e.degraded || focus.has(e.source) || focus.has(e.target))
    }
    const used = new Set(keepEdges.flatMap((e) => [e.source, e.target]))
    const keepNodes = g.nodes.filter((n) => used.has(n.id) || n.root || n.obvious)
    const pos = layout(keepNodes.map((n) => n.id), keepEdges)
    const nodes: Node[] = keepNodes.map((n) => ({
      id: n.id, position: pos.get(n.id)!, data: { label: n.id }, sourcePosition: Position.Right, targetPosition: Position.Left,
      className: `gnode ${n.root ? 'gnode-root' : ''} ${n.obvious ? 'gnode-obvious' : ''} ${n.candidate ? '' : 'gnode-noncand'}`,
    }))
    const edges: Edge[] = keepEdges.map((e) => ({
      id: e.id, source: e.source, target: e.target, animated: e.degraded,
      label: e.rel !== null && e.degraded ? `${e.rel >= 0 ? '+' : ''}${Math.round(e.rel * 100)}%` : undefined,
      className: e.degraded ? 'gedge-degraded' : 'gedge',
      markerEnd: { type: MarkerType.ArrowClosed, color: e.degraded ? '#ff5d5d' : '#5b6782' },
    }))
    return { nodes, edges }
  }, [inv, onlyDegradedContext])

  if (!inv.graph.available) {
    return (
      <section className="panel">
        <h3>Service dependency graph</h3>
        <p className="muted">This system (Sock Shop) has no traces in RE2, so no call graph can be built from data. The diagnosis here rests on metrics and logs only — we do not draw a graph we cannot prove.</p>
      </section>
    )
  }
  return (
    <section className="panel">
      <h3>Service dependency graph <span className="muted small">— caller → callee from traces; red animated = calls got slower after the incident start</span></h3>
      <div className="graph-box">
        <ReactFlow nodes={nodes} edges={edges} fitView nodesDraggable proOptions={{ hideAttribution: true }} minZoom={0.2}>
          <Background color="#1f2638" gap={22} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <div className="legend"><span className="lg lg-root" /> diagnosed root cause <span className="lg lg-obvious" /> obvious suspect <span className="lg lg-degraded" /> degraded call edge</div>
    </section>
  )
}
