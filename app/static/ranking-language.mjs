/**
 * Conservative script heuristic, not a language identification or translation model.
 * It only warns about visibly different Han/Latin inputs. Bilingual and sparse
 * text remain inconclusive; neither provenance, scores nor candidate order change.
 */
export function detectRankingScript(value) {
  const text = typeof value === 'string' ? value : '';
  const han = (text.match(/\p{Script=Han}/gu) || []).length >= 4;
  const words = text.match(/\p{Script=Latin}+/gu) || [];
  // Short technical abbreviations such as PLC, AI and dB do not establish Latin
  // dominance. Requiring a long word or two substantive words avoids that warning.
  const substantive = words.filter(word => Array.from(word).length >= 4);
  const latin = substantive.some(word => Array.from(word).length >= 6) || substantive.length >= 2;
  return han && latin ? 'mixed' : han ? 'han' : latin ? 'latin' : 'undetermined';
}

export function diagnoseRankingLanguages(query, records = []) {
  const query_script = detectRankingScript(query);
  const candidate_counts = {han: 0, latin: 0, mixed: 0, undetermined: 0};
  const mismatch_ids = [];
  let mismatch_count = 0;
  for (const record of Array.isArray(records) ? records : []) {
    const passage = ['title', 'abstract'].map(key => typeof record?.[key] === 'string' ? record[key] : '').join('\n');
    const script = detectRankingScript(passage);
    candidate_counts[script]++;
    if ((query_script === 'han' && script === 'latin') || (query_script === 'latin' && script === 'han')) {
      mismatch_count++;
      const id = record?.id ?? record?.publication_number;
      if (typeof id === 'string' && id) mismatch_ids.push(id);
    }
  }
  const language = query_script === 'han' ? '中文汉字' : '英文等拉丁文字';
  const other = query_script === 'han' ? '英文等拉丁文字' : '中文汉字';
  const message = mismatch_count
    ? `文字特征提示：当前评分主题以${language}为主，候选中有 ${mismatch_count} 条以${other}为主。跨语种输入可能影响绝对分数；可核对后手动填写与材料同语种的简短技术主题，再主动重排。此提示仅依据文字特征，不能判断翻译或相关性对错；原始分数和材料均保留。`
    : '';
  return {query_script, candidate_counts, mismatch_count, mismatch_ids, message};
}
