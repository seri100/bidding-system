import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mergeSmart} from '../lib/smart-merge.ts';
const prior={observedAt:'2026-01-01T10:00:00Z',key:'N',source:'g2b',number:'N-000',classification:'0',rebid:'000',baseAmount:'1000',plannedAmount:'995',aValue:'50',netCost:'900',firstBidAmount:'902',lowerPercent:'90',family:'F',agency:'A',industry:'I',region:'R',sourceUrl:'https://example.org',ownBidAmount:'',ownRank:null,rule:null,priceRegime:{a:'apply',cost:'apply'}};
test('Partial historical data preserves existing amounts and applicability',()=>{const r=mergeSmart(prior,{...prior,aValue:'',netCost:'',priceRegime:{a:'unknown',cost:'unknown'}});assert.equal(r.aValue,'50');assert.equal(r.netCost,'900');assert.equal(r.priceRegime.a,'apply');assert.equal(prior.aValue,'50')});
test('Conflicting labels and identities are rejected',()=>{assert.throws(()=>mergeSmart(prior,{...prior,firstBidAmount:'903'}));assert.throws(()=>mergeSmart(prior,{...prior,rebid:'001'}))});
