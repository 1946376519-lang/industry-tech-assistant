import {checkEvidenceRunForReuse} from './patent-evidence-state.mjs';
import {checkComparisonRevisionForReuse} from './patent-comparison-state.mjs';

const copy = value => structuredClone(value);
const fail = message => { throw Object.assign(Error(message), {kind: 'invalid_source'}); };

/** Recheck adopted cached material. This module never fetches or changes an entry. */
export async function verifyMultiPatentBundle(context, publicationNumber) {
  try {
    const record = context.smart_state?.record;
    const row = record?.records?.find(item => item.publication_number === publicationNumber);
    const entry = record?.evidence_cards?.[publicationNumber];
    if (!row || !entry || entry.run?.schema_version !== 'patent-evidence-card/1.1') fail('需要当前检索中的1.1采用证据卡。');
    const fulltext = copy(record.fulltexts_loaded?.[publicationNumber]);
    const run = await checkEvidenceRunForReuse(entry.run, record, publicationNumber, fulltext);
    const comparison = record.condition_comparisons?.[publicationNumber];
    let revision = comparison?.entry?.revision
      ? await checkComparisonRevisionForReuse(comparison.entry.revision, context.comparison_contexts[publicationNumber]) : null;
    const sourceHash = run.source_snapshot.source_hash;
    const units = new Map(run.source_units.map(unit => [unit.unit_id, unit]));
    const enrich = citation => {
      const unit = units.get(citation.unit_id);
      if (!unit || unit.section !== citation.section || unit.paragraph_id !== citation.paragraph_id || unit.text !== citation.quote)
        fail('引用与本件采用稿的原文单元不一致。');
      return {...citation, publication_number: publicationNumber, source_hash: sourceHash, start: unit.start, end: unit.end};
    };
    for (const group of ['technical_points', 'conditions', 'limitations', 'inferences'])
      run.model_draft[group] = run.model_draft[group].map(item => ({...item, citations: item.citations.map(enrich)}));
    run.model_draft.relevance.citations = run.model_draft.relevance.citations.map(enrich);
    if (revision) revision.result.comparisons = revision.result.comparisons.map(item => ({...item, citations: item.citations.map(enrich)}));
    return {publication_number: publicationNumber, title: run.title, fulltext, source_hash: sourceHash,
      source_units: copy(run.source_units), evidence_entry: {run, review_notes: entry.review_notes || '', notes_need_review: Boolean(entry.notes_need_review)},
      comparison_revision: revision, comparison_notes: {review_notes: comparison?.entry?.review_notes || '',
        notes_need_review: Boolean(comparison?.entry?.notes_need_review)}};
  } catch (error) { if (!error.kind) error.kind = 'invalid_source'; throw error; }
}
