import test from 'node:test';
import assert from 'node:assert/strict';
import {runtime, flush, T} from './lineage/runtime.mjs';
import {cardGlobals, CARD_WRAPPERS} from './lineage/appointment-card.mjs';
// Minimal DOM surface for the real renderList → Card.cardHtml → wireCards chain.
function button() {
  const listeners = new Map();
  return {addEventListener:(type, fn)=>listeners.set(type,fn),click:()=>listeners.get('click')?.()};
}
function hostDOM() {
  let html = '', cards = [];
  return {style:{},getAttribute:()=>true,querySelectorAll:()=>cards,
    get innerHTML(){return html;},set innerHTML(value){
      html = value;
      cards = [...value.matchAll(/<section class="req req-rich req-st-\w+" data-state="\w+" data-idx="(\d+)"(?: id="turno-[^"]*")?>([\s\S]*?)<\/section>/g)].map(([,idx,content])=>{
        const yes=button(), no=button(), cancel=button();
        const cell={innerHTML:'',querySelector:s=>s==='[data-si]'?yes:no}; cancel.parentElement=cell;
        return {content,cancel,yes,getAttribute:key=>key==='data-idx'?idx:null,querySelector:s=>s==='[data-cancel]'?cancel:null};
      });
    }
  };
}
for (const retained of [false,true]) test(`lineage: cancellation targets its own request after prepend (${retained ? 'retained old card' : 'repainted card'})`, async () => {
  const host=hostDOM(), posts=[];
  const c=runtime('static/platform/account-requests.mjs',['renderList','wireCards','avisoHtml','cancelConfirmHtml','turnoQue',...CARD_WRAPPERS],{
    host,alive:()=>true,injectCardsStyle(){},renderFeed(){},titleRowHtml:()=>'',
    ...cardGlobals({dates:null,T,esc:String,serviceName:it=>it.servicio_id}),
    nombreServicio:it=>it.servicio_id,esc:String,
    load(){},fetch:async(url,options)=>{posts.push({url,options});return new Response('{}');}
  }, 'var avisoLista = "";');
  const old={id:'old-request',estado:'pendiente',servicio_id:'Original appointment'};
  const items=[old]; c.renderList(items);
  const oldCard=host.querySelectorAll('.req')[0];
  assert.match(oldCard.content,/Original appointment/);
  items.unshift({id:'new-request',estado:'pendiente',servicio_id:'New appointment'});
  c.renderList(items);
  const repainted=host.querySelectorAll('.req')[1];
  assert.equal(repainted.getAttribute('data-idx'),'1');
  const card=retained?oldCard:repainted;
  card.cancel.click(); card.yes.click(); await flush();
  assert.deepEqual(posts.map(x=>x.url),['/api/requests/old-request/cancel']);
  assert.equal(posts[0].options.method,'POST');
});
