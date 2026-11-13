import test from 'node:test';
import assert from 'node:assert/strict';
import {resolveWorkbenchPage} from '../app/static/workbench.mjs';

test('empty and unknown fragments open the overview, while public pages resolve explicitly', () => {
  for (const [hash, page, source] of [
    ['', 'overview', 'paper'], ['#unknown', 'overview', 'paper'],
    ['#overview', 'overview', 'paper'], ['#demand', 'demand', 'paper'],
    ['#search', 'search', 'paper'], ['#patents', 'search', 'patent'],
    ['#analysis', 'analysis', 'paper'], ['#brief', 'brief', 'paper'],
    ['#all', 'all', 'paper'],
  ]) assert.deepEqual(resolveWorkbenchPage(hash), {page, source});
});

test('existing demand, paper, patent and technical anchors resolve before the DOM exists', () => {
  for (const [hash, page, source] of [
    ['#card-heading', 'demand', 'paper'], ['#input-heading', 'demand', 'paper'],
    ['#retrieval-heading', 'search', 'paper'], ['#result-heading', 'search', 'paper'],
    ['#recommended-heading', 'search', 'paper'], ['#patent-heading', 'search', 'patent'],
    ['#patent-smart-heading', 'search', 'patent'],
    ['#technical-workspace-panel', 'analysis', 'paper'],
  ]) assert.deepEqual(resolveWorkbenchPage(hash), {page, source});
});

test('arbitrary descendants follow their actual owning view and patent source', () => {
  const source = {dataset: {workbenchSource: 'patent'}};
  const view = {dataset: {workbenchView: 'search'}};
  const doc = {getElementById: id => id === 'candidate-routes-panel' ? {
    closest: selector => selector === '[data-workbench-source]' ? source :
      selector === '[data-workbench-view]' ? view : null,
  } : null};
  assert.deepEqual(resolveWorkbenchPage('#candidate-routes-panel', doc), {page: 'search', source: 'patent'});
});

test('a dynamic technical brief descendant opens the brief and malformed escaping stays safe', () => {
  const part = {dataset: {workbenchPart: 'brief'}};
  const doc = {getElementById: id => id === '动态简报' ? {
    closest: selector => selector === '[data-workbench-part]' ? part : null,
  } : null};
  assert.deepEqual(resolveWorkbenchPage('#%E5%8A%A8%E6%80%81%E7%AE%80%E6%8A%A5', doc), {page: 'brief', source: 'paper'});
  assert.deepEqual(resolveWorkbenchPage('#%E0%A4%A', doc), {page: 'overview', source: 'paper'});
});
