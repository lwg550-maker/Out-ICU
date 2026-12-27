// Offline contract test. The toy function below has NO trained parameters and is not for risk estimation.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const read = rel => fs.readFileSync(path.join(__dirname,rel),"utf8");
const dir = "code/Renew/calculator11/";
const html = read(dir+"english_release/page_en.html");
const ids = [...html.matchAll(/<(?:input|select) id="([^"]+)"/g)].map(x=>x[1]);
const names = JSON.parse(read("definitions/SELECTED_INPUTS.json"))["11"].manual_fields;
assert.deepEqual(ids.sort(), [...names].sort());
assert.equal(html.split("__MODEL__").length,2);
assert.equal(html.split("__ENGINE__").length,2);
const ctx = vm.createContext({});
vm.runInContext(read(dir+"scorer.js"),ctx);
const toy = {knots:[10,20,30],motor:[3,8],wpr:0,med:[0,0,0,0,0],
             lim:Array.from({length:5},()=>[0,100]),rate:1,base:[0.125,0.25],trees:[]};
const blank = Object.fromEntries(names.map(k=>[k,null]));
const input = {...blank,age_at_admit:30,charlson_prior_no_age:0};
const result = ctx.score(input,toy);
assert.deepEqual([...result.risks],toy.base.map(h=>1-Math.exp(-h)));
assert.ok(result.risks[0]<=result.risks[1] && result.risks.every(x=>x>=0 && x<=1));
const probe = (col,cut)=>({...toy,trees:[[[col,cut,1,2],[0],[1]]]});
for (let i=1;i<=6;i++) {
  const row = {...input,selected_gcsm:i,gcsm_assessment_age_hours:12};
  assert.equal(ctx.score(row,probe(3,i-0.5)).raw,1);
  assert.equal(ctx.score(row,probe(3,i)).raw,0);
  assert.equal(ctx.score(row,probe(4,10)).raw,1);
  assert.equal(ctx.score(row,probe(5,0)).raw,0);
}
assert.equal(ctx.score(input,probe(5,0)).raw,1);
for (const changes of [{selected_gcsm:5},{gcsm_assessment_age_hours:12},
  {selected_gcsm:3,gcsm_assessment_age_hours:0},{wpr_wbc:8},{wpr_wbc:8,wpr_platelet:0},
  {initial_gcs_total:16},{spo2_last:101},{age_at_admit:17}]) {
  assert.throws(()=>ctx.score({...input,...changes},toy));
}
console.log("PASS: unpopulated calculator template, 11 controls and native scorer using artificial constants only.");
