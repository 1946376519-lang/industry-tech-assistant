import test from 'node:test';
import assert from 'node:assert/strict';
import {runtimeStatusText} from '../app/static/runtime-status.mjs';

test('budget display distinguishes shared estimates, queue and unknown configuration',()=>{
 assert.match(runtimeStatusText({enabled:false}),/未开启/);
 const text=runtimeStatusText({enabled:true,budget_microcny:2000000,charged_microcny:120000,attempts:3,inflight:1,queued:2,halted:false,day_local:'2026-10-25'});
 for(const word of ['共享','0.12','2.00','3','2','估算'])assert.ok(text.includes(word));
 assert.match(runtimeStatusText({enabled:true,budget_microcny:2000000,charged_microcny:2000000,attempts:3,inflight:0,queued:0,halted:true,day_local:'2026-10-25'}),/已暂停/);
});

test('missing and malformed budget data cannot be shown as zero cost',()=>{
 for(const value of [null,{}, {enabled:true}, {enabled:true,budget_microcny:NaN}, {enabled:true,budget_microcny:2000000,charged_microcny:-1}])assert.match(runtimeStatusText(value),/未取得/);
});
