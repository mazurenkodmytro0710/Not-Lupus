import { HELP } from './glossary'

/** Small "?" badge with a one-sentence explanation (hover or keyboard focus). */
export function Help({ term }: { term: keyof typeof HELP }) {
  return (
    <span className="help" tabIndex={0} aria-label={HELP[term]}>
      ?<span className="help-tip" role="tooltip">{HELP[term]}</span>
    </span>
  )
}
