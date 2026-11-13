const sentenceEnd=character=>/[。！？!?；;\n]/u.test(character);
// Match Python str.strip(): JS trim differs for NEL, control separators and BOM.
export const hasEvidenceText=text=>/[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/u.test(text);

export function evidenceSourceUnits(source){
 const units=[];
 for(const section of ['claims','description'])for(const paragraph of source[section]){
  const characters=Array.from(paragraph.text);let start=0;
  const append=end=>{
   for(let offset=start;offset<end;offset+=500){
    const stop=Math.min(offset+500,end),text=characters.slice(offset,stop).join('');
    if(hasEvidenceText(text))units.push({unit_id:`u${String(units.length+1).padStart(6,'0')}`,section,paragraph_id:paragraph.id,start:offset,end:stop,text});
   }
   start=end;
  };
  for(let index=0;index<characters.length;index++)if(sentenceEnd(characters[index])&&!sentenceEnd(characters[index+1]||''))append(index+1);
  if(start<characters.length)append(characters.length);
 }
 return units;
}
