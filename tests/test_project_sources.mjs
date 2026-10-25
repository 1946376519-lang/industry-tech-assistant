import test from 'node:test';
import assert from 'node:assert/strict';
const mod=await import('../app/static/project-sources.mjs').catch(()=>({}));
test('patent analysis source keeps real publication and section identities and partial scope',()=>{
 assert.equal(typeof mod.patentTechnicalSource,'function','patent source selector must exist');
 const fulltext={provider:'CNIPA重点产业专利信息服务平台',source_url:'https://chinaip.cnipa.gov.cn/chinaip/index.html',retrieved_at:'2026-10-25T01:00:00Z',status:'partial',claims:[{id:'cl0001',text:'原文权利要求'}],description:[],missing_sections:['description']};
 const source=mod.patentTechnicalSource({publication_number:'CN101039210A',title:'公开材料'},fulltext);
 assert.equal(source.source_id,'CN101039210A');assert.equal(source.coverage,'excerpt');assert.deepEqual(source.paragraphs,[{id:'cl:cl0001',text:'原文权利要求'}]);
 assert.equal(source.origin_url,fulltext.source_url);
 const complete=mod.patentTechnicalSource({publication_number:'CN101039210A',title:'公开材料'},{...fulltext,status:'available',missing_sections:[],description:[{id:'p0001',text:'说明书原文'}]});
 assert.equal(complete.coverage,'full_text');assert.equal(complete.paragraphs[1].id,'p:p0001');
});
