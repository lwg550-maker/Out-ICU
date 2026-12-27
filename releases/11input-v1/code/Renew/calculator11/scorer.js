"use strict";
function score(input,m) {
  function n(k,lo,hi,integer=false,optional=false){
    const x=input[k];if(optional&&x===null)return null;
    if(typeof x!=="number"||!Number.isFinite(x)||x<lo||x>hi||(integer&&!Number.isInteger(x)))throw Error("请检查输入："+k);
    return x;
  }
  const a=n("age_at_admit",18,Infinity), c=n("charlson_prior_no_age",0,Infinity,true),g=n("selected_gcsm",1,6,true,true),t=n("gcsm_assessment_age_hours",0,Infinity,false,true);
  if((g===null)!==(t===null)||t===0)throw Error("末次可靠 GCS-M 和时间间隔应同时有效（间隔须大于零），或同时无法评估。");
  const w=n("wpr_wbc",0,Infinity,false,true),pl=n("wpr_platelet",0,Infinity,false,true);
  if((w===null)!==(pl===null)||w===0||pl===0)throw Error("WPR 需要同标本的两项正值，或两项均不可用。");
  const v=[n("initial_gcs_total",3,15,true,true),n("spo2_last",0,100,false,true),n("wbc_absolute_last",0,500,false,true),n("bun_last",0,300,false,true),n("inr_last",0.5,20,false,true)];
  const [k1,k2,k3]=m.knots, pos=k=>Math.max(a-k,0)**3;
  const spline=(pos(k1)-pos(k2)*(k3-k1)/(k3-k2)+pos(k3)*(k2-k1)/(k3-k2))/(k3-k1)**2;
  const x=[a,spline,c,g??m.motor[0],t??m.motor[1],+(g===null),w===null?m.wpr:Math.log2(w)-Math.log2(pl),+(w===null),
    ...v.map((v,i)=>Math.min(Math.max(v??m.med[i],m.lim[i][0]),m.lim[i][1]))].map(Math.fround);
  if(x.some(z=>!Number.isFinite(z)))throw Error("输入超出数值可处理范围。");
  let raw=0;for(const tree of m.trees){let i=0;while(tree[i].length!==1){const [f,cut,l,r]=tree[i];i=x[f]<=cut?l:r;}raw+=m.rate*tree[i][0];}
  const risks=m.base.map(h=>1-Math.exp(-h*Math.exp(raw)));
  if(!risks.every(p=>Number.isFinite(p)&&p>=0&&p<=1)||risks[0]>risks[1])throw Error("输出验证失败。");
  return {raw,risks,display:risks.map(p=>(p*100).toFixed(1)+"%")};
}
