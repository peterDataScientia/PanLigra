"""Batch Studio: reuse PanLigra's native publication editor for many complexes."""
import argparse
import base64
import csv
import hashlib
import json
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def _json(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")

EXPORT_SIZE_JS = r"""
function sceneSvg(){
    const original=originalCanvasGeometry(), target=exportCanvasGeometry();
    const inner=new DOMParser().parseFromString(originalSceneSvg(),'image/svg+xml').documentElement;
    inner.removeAttribute('style');inner.setAttribute('x','0');inner.setAttribute('y','0');
    const pad=Math.min(20,Math.round(Math.min(target.width,target.height)*.025));inner.setAttribute('x',pad);inner.setAttribute('y',pad);inner.setAttribute('width',target.width-2*pad);inner.setAttribute('height',target.height-2*pad);
    inner.setAttribute('viewBox','0 0 '+original.width+' '+original.height);
    inner.setAttribute('preserveAspectRatio','xMidYMid meet');
    const outer=document.createElementNS('http://www.w3.org/2000/svg','svg');
    outer.setAttribute('xmlns','http://www.w3.org/2000/svg');
    outer.setAttribute('width',target.width);outer.setAttribute('height',target.height);
    outer.setAttribute('viewBox','0 0 '+target.width+' '+target.height);
    const bg=document.createElementNS('http://www.w3.org/2000/svg','rect');
    bg.setAttribute('width',target.width);bg.setAttribute('height',target.height);bg.setAttribute('fill','#fff');
    outer.append(bg,inner);
    return new XMLSerializer().serializeToString(outer);
}
"""
BATCH_EDITOR_CSS = """
/* Batch-only application chrome; SVG scientific scene untouched. */
html,body{height:100%;margin:0!important;overflow:hidden;background:#eef2f7;color:#101e32;font-family:Arial,sans-serif}
body{display:flex;flex-direction:column;min-height:0}
#pv-root{flex:1;min-height:0;display:grid!important;grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr);gap:0;width:100%;overflow:hidden}
#pv-root.batch-inspector-open{grid-template-columns:minmax(0,1fr) minmax(280px,330px)}
#pv-toolbar{grid-column:1/-1;grid-row:1;position:relative;top:auto;z-index:40;border-radius:0;padding:3px 6px;gap:4px;box-shadow:none}
#pv-wrap{grid-column:1;grid-row:2;min-height:0;min-width:0;overflow:hidden;display:flex;flex-direction:row;border-radius:0}\n#pv-stage{min-width:0}
#pv-stage{flex:1;min-height:0;overflow:auto!important;padding:3px;background:#edf1f6}
#pv-sync-grid{min-width:0;align-items:start}
#pv-style-panel{grid-column:2;grid-row:2;position:relative;top:auto;min-height:0;max-height:none;overflow:auto;border-radius:0;border:0;border-left:1px solid #b9c8da;padding:10px;box-shadow:none;background:white}
#pv-style-panel .pv-style-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
#pv-style-panel .pv-style-grid section{padding:8px;background:#fff;border:1px solid #c5cfdd}
#pv-style-panel .pv-style-row{gap:5px;margin:5px 0}
#pv-style-panel :is(label,h4,strong,output,span,.pv-style-help){color:#142238;font-weight:700}
#pv-style-panel .pv-style-row label{font-size:12px}
#pv-style-panel :is(input,select,button){color:#111e30;font:600 12px Arial,sans-serif;max-width:100%}
#pv-style-panel select{min-width:0}\n#pv-style-panel details summary{cursor:pointer;font-weight:800;color:#142238;padding:5px 0}\n#pv-style-panel :is(select,input[type=number],button){min-height:28px;border:1px solid #aebfd1;border-radius:5px;background:#fff}\n#pv-style-panel input[type=number]{width:64px}\n#pv-style-panel .pv-style-actions button{flex:1}
#pv-toolbar :is(button,summary,select){font-size:11px;font-weight:500;padding:3px 6px;min-height:24px;line-height:1.2}\n#pv-toolbar .pv-tool-menu summary{font-size:11px;font-weight:600;padding:4px 7px;border-radius:4px}\n#pv-toolbar .group{gap:3px;padding-right:4px}\n#pv-toolbar .pv-menu-panel button{min-height:26px;font-size:11px;padding:5px 7px}\n#pv-status{font-size:10px!important;padding:3px 6px!important}
#pv-status{max-width:32%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#pv-style-panel .pv-style-help{font-size:11px;font-weight:500;overflow-wrap:anywhere}
#pv-style-panel .pv-style-row label{font-weight:600}
#pv-toolbar button:not(.active):not(.primary){color:#10243d}
#pv-interaction-records{flex:0 0 36px;min-width:0;min-height:0;margin:0;border:0;border-left:1px solid #ccd5e0;border-radius:0;max-height:none;overflow:hidden;display:flex;flex-direction:column;background:white;box-shadow:none}
#pv-interaction-records.open{flex-basis:clamp(280px,30%,420px)}
#pv-interaction-records .head{flex:none;padding:6px;gap:6px;flex-wrap:wrap;align-items:center}
#pv-interaction-records .title{font-size:12px;font-weight:600}
#pv-interaction-records .summary{font-size:10px;font-weight:500;color:#475569}
#pv-interaction-toggle{font-size:11px!important;padding:3px 6px!important;min-height:26px!important}
#pv-interaction-records:not(.open) .head{padding:4px;justify-content:center}
#pv-interaction-records:not(.open) .head>div{display:none}
#pv-interaction-records:not(.open) #pv-interaction-toggle{writing-mode:vertical-rl;padding:8px 4px!important}
#pv-interaction-records.open #pv-interaction-table-wrap{flex:1;min-height:0;max-height:none;overflow:auto}
#pv-interaction-table{min-width:0;width:100%;font-size:10px;table-layout:auto}
#pv-interaction-table th,#pv-interaction-table td{font-size:10px;padding:6px 4px;white-space:normal;overflow-wrap:anywhere}
#pv-interaction-table th{font-weight:600}
@media(max-width:640px){#pv-interaction-records.open{flex-basis:45%;}#pv-interaction-table{min-width:280px}}
@media(max-width:720px){#pv-root.batch-inspector-open{grid-template-columns:minmax(0,1fr) minmax(210px,42%)}#pv-style-panel{padding:5px}}
"""
BRIDGE = r"""
async function batchOfflinePDF(returnBlob=false,scaleOverride=null){
  const g=scaledExportGeometry();if(scaleOverride!==null){g.scale=scaleOverride;g.width=Math.round(g.baseWidth*g.scale);g.height=Math.round(g.baseHeight*g.scale)} const name=(state.site||'PanLigra').replace(/[^a-zA-Z0-9_.-]/g,'_')+'_edited_'+g.scale+'x.pdf';
  status.textContent='Preparing offline PDF…';
  try{
    if(g.width*g.height>40000000)throw Error('Export exceeds 40 million pixels; reduce scale or dimensions.');
    const image=await new Promise((resolve,reject)=>{
      const url=URL.createObjectURL(new Blob([sceneSvg()],{type:'image/svg+xml;charset=utf-8'}));
      const im=new Image();
      im.onload=()=>{URL.revokeObjectURL(url);resolve(im)};
      im.onerror=()=>{URL.revokeObjectURL(url);reject(Error('Cannot rasterize figure'))};
      im.src=url;
    });
    const canvas=document.createElement('canvas');canvas.width=g.width;canvas.height=g.height;
    const ctx=canvas.getContext('2d',{alpha:false});ctx.fillStyle='#fff';ctx.fillRect(0,0,g.width,g.height);ctx.drawImage(image,0,0,g.width,g.height);
    const rgba=ctx.getImageData(0,0,g.width,g.height).data;
    let rgb=new Uint8Array(g.width*g.height*3);
    for(let i=0,j=0;i<rgba.length;i+=4){rgb[j++]=rgba[i];rgb[j++]=rgba[i+1];rgb[j++]=rgba[i+2]}
    let filter='';
    if(typeof CompressionStream==='function'){
      rgb=new Uint8Array(await new Response(new Blob([rgb]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer());
      filter=' /Filter /FlateDecode';
    }
    const enc=new TextEncoder(), parts=[], offsets=[0];let length=0;
    const add=v=>{const p=typeof v==='string'?enc.encode(v):v;parts.push(p);length+=p.length};
    const obj=(n,body)=>{offsets[n]=length;add(n+' 0 obj\n');add(body);add('\nendobj\n')};
    const w=(g.baseWidth*.75).toFixed(4),h=(g.baseHeight*.75).toFixed(4);
    add('%PDF-1.4\n');
    obj(1,'<< /Type /Catalog /Pages 2 0 R >>');
    obj(2,'<< /Type /Pages /Kids [3 0 R] /Count 1 >>');
    obj(3,'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 '+w+' '+h+'] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>');
    offsets[4]=length;add('4 0 obj\n<< /Type /XObject /Subtype /Image /Width '+g.width+' /Height '+g.height+' /ColorSpace /DeviceRGB /BitsPerComponent 8'+filter+' /Length '+rgb.length+' >>\nstream\n');add(rgb);add('\nendstream\nendobj\n');
    const commands='q\n'+w+' 0 0 '+h+' 0 0 cm\n/Im0 Do\nQ\n';
    obj(5,'<< /Length '+enc.encode(commands).length+' >>\nstream\n'+commands+'endstream');
    const xref=length;add('xref\n0 6\n0000000000 65535 f \n');
    for(let i=1;i<=5;i++)add(String(offsets[i]).padStart(10,'0')+' 00000 n \n');
    add('trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n');
    const result=new Blob(parts,{type:'application/pdf'});if(returnBlob)return result;
    download(name,'application/pdf',result);
    status.textContent='Offline PDF exported ('+g.width+' × '+g.height+' pixels, lossless raster).';
  }catch(e){if(returnBlob)throw e;status.textContent='PDF export failed: '+e.message;alert(status.textContent)}
}
const batchPdfButton=document.getElementById('pv-pdf');
batchPdfButton.onclick=()=>{if(window.jspdf?.jsPDF && typeof window.jspdf.jsPDF.API.svg==='function')return exportPDF();return batchOfflinePDF()};

window.panligraBatch = {
    snapshot: () => clone(state),
    figureSize: () => ({width:state.batchFigureSize?.width||state.width,height:state.batchFigureSize?.height||state.height}),
    setFigureSize: (width,height) => {
        if(!Number.isInteger(width)||!Number.isInteger(height)||width<300||height<300||width>5000||height>5000)throw Error('Figure dimensions must be integers from 300 to 5000 px.');
        pushUndo();state.batchFigureSize={width,height};
        status.textContent='Export figure: '+width+' × '+height+' px; original geometry preserved.';
    },
    svg: () => sceneSvg(),
    pdf: scale => batchOfflinePDF(true,scale),
    png: async scale => {
        const g=exportCanvasGeometry(),w=Math.round(g.width*scale),h=Math.round(g.height*scale);
        if(w*h>40000000)throw Error('Export exceeds 40 million pixels; reduce scale or dimensions.');
        const url=URL.createObjectURL(new Blob([sceneSvg()],{type:'image/svg+xml;charset=utf-8'}));
        try{
            const im=await new Promise((ok,fail)=>{const i=new Image();i.onload=()=>ok(i);i.onerror=()=>fail(Error('SVG rasterization failed'));i.src=url});
            const c=document.createElement('canvas');c.width=w;c.height=h;const ctx=c.getContext('2d',{alpha:false});ctx.fillStyle='#fff';ctx.fillRect(0,0,w,h);ctx.drawImage(im,0,0,w,h);
            return await new Promise((ok,fail)=>c.toBlob(b=>b?ok(b):fail(Error('PNG encoding failed')),'image/png'));
        }finally{URL.revokeObjectURL(url)}
    },
    restore: candidate => loadLayoutObject(candidate),
    style: () => clone(state.style),
    applyStyle: style => {
        pushUndo();
        for (const key of ['residue','distance','interactions','interactionWidth','note','arrow']) {
            if (style[key] !== undefined) state.style[key] = clone(style[key]);
        }
        syncStylePanel(); syncCanvasUI(); renderAnnotations(); renderSelection();
    }
};
"""

SHELL = r"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>PanLigra Batch Studio</title>
<style>
*{box-sizing:border-box}html,body{height:100%;margin:0}body{display:flex;flex-direction:column;font:14px Arial,sans-serif;color:#172033;background:#eef2f7}
header{flex:none;background:#fff;border-bottom:1px solid #cbd5e1;padding:4px 8px;display:flex;flex-direction:column;gap:3px}
.brand{display:flex;align-items:center;gap:6px;margin:0;min-height:23px}.brand img{width:20px;height:20px;object-fit:contain}.brand strong{font-size:15px;color:#142b50}.brand small{font-size:10px;color:#64748b}.mode{margin-left:auto;font-size:10px;color:#475569;white-space:nowrap}
nav{display:flex;gap:4px;flex-wrap:wrap;align-items:center}button,select{font:500 11px/1.2 Arial,sans-serif;padding:3px 7px;border:1px solid #b9c8da;border-radius:4px;background:white;color:#10243d;min-height:25px;white-space:nowrap}button:disabled,select:disabled{opacity:.45}button{cursor:pointer}button:hover:not(:disabled){background:#eaf1fa}button.primary{background:#17488a;color:#fff;border-color:#17488a;font-weight:600}button.primary:hover:not(:disabled){background:#12386c}#pick{width:190px;min-width:90px;max-width:28vw}.separator{height:18px;border-left:1px solid #cbd5e1;margin:0 1px}
#editor{display:block;flex:1;min-height:0;width:100%;border:0;background:white}#status{margin:0;color:#475569;font-size:10px;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}.progress{height:2px;background:#e2e8f0;margin:0;border-radius:2px;overflow:hidden}.progress span{display:block;height:100%;background:#17488a;width:0}
header.ribbon-collapsed nav .ribbon-extra{display:none!important}
header.ribbon-collapsed .brand{margin-bottom:0}
#ribbonToggle{margin-left:6px;white-space:nowrap}
#ribbonToggle[aria-expanded="false"]{background:#eaf1fa}
</style>
<header><div class="brand"><img id="logo" alt="" src="__BATCH_LOGO__"><strong>PanLigra</strong><small>Batch Studio · __BATCH_VERSION__</small><span id="status" role="status"></span><span class="mode" id="mode"></span><button id="ribbonToggle" aria-expanded="true" aria-controls="batchRibbon" title="Expand or collapse batch ribbon">▴ Hide ribbon</button></div><nav id="batchRibbon">
<button id="prev" title="Previous complex" aria-label="Previous complex">‹</button><select id="pick" aria-label="Complex"></select><button id="next" title="Next complex" aria-label="Next complex">›</button>
<button class="primary" id="approve">Save &amp; Next</button><span class="separator ribbon-extra"></span>
<button class="ribbon-extra" id="fit" title="Fit figure to viewport">Fit</button><button class="ribbon-extra" id="minus" aria-label="Zoom out">−</button><button class="ribbon-extra" id="plus" aria-label="Zoom in">+</button><span class="ribbon-extra" id="zoom" aria-live="polite">Fit</span><button class="ribbon-extra" id="figsize">Size</button>
<span class="separator ribbon-extra"></span><button class="ribbon-extra" id="toggle3d">Show 3D</button><button class="ribbon-extra" id="global" title="Apply style to all complexes">Style all</button>
<button id="save" title="Save editable HTML">Save HTML</button><button class="ribbon-extra" id="export" title="Export batch (ZIP)">Batch ZIP</button>
</nav><dialog id="batchExportDialog"><form method="dialog"><h2>Batch export</h2><label><input type="checkbox" id="outSvg" checked> SVG (vector)</label><br><label><input type="checkbox" id="outPng"> PNG</label><br><label><input type="checkbox" id="outPdf"> PDF (lossless raster)</label><p><label>Raster scale <select id="batchScale"><option value="1">1×</option><option value="2">2×</option><option value="4" selected>4×</option><option value="6">6×</option></select></label></p><button type="button" class="primary" id="runBatchExport">Export ZIP</button> <button value="cancel">Cancel</button></form></dialog><dialog id="sizeDialog" style="border:1px solid #9eb0c6;border-radius:9px;padding:18px;color:#10243d;max-width:95vw"><form method="dialog"><h2 style="margin:0 0 12px;font-size:18px">Figure dimensions</h2><div style="display:flex;gap:12px;flex-wrap:wrap"><label>Width (px)<br><input id="figw" type="number" min="300" max="5000" step="1" required style="width:110px;padding:7px"></label><label>Height (px)<br><input id="figh" type="number" min="300" max="5000" step="1" required style="width:110px;padding:7px"></label></div><p><label><input type="checkbox" id="lockratio" checked> Lock aspect ratio</label></p><p style="font-size:12px;max-width:330px">Sets SVG, PNG and PDF export dimensions. The molecular geometry stays locked; different aspect ratios add white margins rather than stretching the figure. The editing canvas remains unchanged.</p><div style="display:flex;gap:8px"><button type="button" id="applysize" class="primary">Apply</button><button type="button" id="applysizeall">Apply to all</button><button value="cancel">Cancel</button></div></form></dialog><div class="progress" role="progressbar" aria-label="Reviewed complexes" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span></span></div></header>
<iframe id="editor" title="PanLigra interaction editor"></iframe>
<script id="batch-data" type="application/json">__BATCH_DATA__</script>
<script>
'use strict';
const data=JSON.parse(document.getElementById('batch-data').textContent);
const $=id=>document.getElementById(id), frame=$('editor');
let current=Math.min(data.index||0,data.entries.length-1), ready=false, busy=false, zoom=1, fit=true, show3d=false;
const entries=data.entries;
const copy=x=>JSON.parse(JSON.stringify(x));
const safeJSON=x=>JSON.stringify(x).replace(/</g,'\\u003c');
function api(){return frame.contentWindow?.panligraBatch}
function view(){
  const doc=frame.contentDocument, svg=doc?.getElementById('pv-svg-canvas'), panel=doc?.getElementById('pv-3d-panel'), grid=doc?.getElementById('pv-sync-grid');
  if(!svg||!panel||!grid)return;
  const inspector=doc.getElementById('pv-style-panel');
  doc.getElementById('pv-root').classList.toggle('batch-inspector-open',inspector.style.display!=='none');
  const available=!!frame.contentWindow?.$3Dmol && !data.offline;
  if(!available)show3d=false;
  panel.style.display=show3d?'':'none';
  grid.style.gridTemplateColumns=show3d?'':'minmax(0,1fr)';
  $('toggle3d').disabled=busy||!available;
  $('toggle3d').textContent=show3d?'Hide 3D':'Show 3D';
  $('mode').textContent=available?'2D + 3D available':'Offline / 2D editor';
  const stage=doc.getElementById('pv-stage');
  const ratio=Number(svg.getAttribute('width'))/Number(svg.getAttribute('height'));
  if(!Number.isFinite(ratio)||ratio<=0)return;
  const availableWidth=Math.max(100,stage.clientWidth-8);
  const availableHeight=Math.max(100,stage.clientHeight-8);
  const baseline=Math.min(availableWidth*(show3d ? 0.52 : 1),availableHeight*ratio);
  const w=Math.round(baseline*(fit?1:zoom));
  svg.style.width=w+'px';svg.style.maxWidth='none';svg.style.height='auto';svg.style.justifySelf=w>availableWidth?'start':'center';
  stage.style.overflow='auto';
  $('zoom').textContent=fit?'Fit':Math.round(zoom*100)+'% of fit';
}
function capture(){if(!ready||!api())throw Error('Editor is not ready');entries[current].layout=api().snapshot();entries[current].svg=api().svg();}
function refresh(message=''){
  $('pick').replaceChildren(...entries.map((e,i)=>new Option((i+1)+'. '+e.id+(e.provenance?.mode==='pdbqt'?' · Pose '+e.provenance.pose+(e.provenance.pose_score_kcal_mol!=null?' ('+e.provenance.pose_score_kcal_mol+' kcal/mol)':''):'')+(e.done?' ✓':''),i)));
  $('pick').value=current;
  $('prev').disabled=busy||current===0;$('next').disabled=busy||current===entries.length-1;
  for(const id of ['approve','global','save','export','fit','minus','plus','figsize'])$(id).disabled=busy||!ready;
  $('pick').disabled=busy;
  $('approve').textContent=current===entries.length-1?'Finish editing':'Save & Next';
  const percent=Math.round(100*entries.filter(e=>e.done).length/entries.length);
  document.querySelector('.progress span').style.width=percent+'%';
  document.querySelector('.progress').setAttribute('aria-valuenow',percent);
  $('status').textContent=((current+1)+' / '+entries.length+' • '+entries.filter(e=>e.done).length+' reviewed • '+data.failures.length+' failed inputs')+(message?' • '+message:'');
}
function openEditor(e){
  return new Promise((resolve,reject)=>{
    frame.onload=()=>{try{
      if(!api())throw Error('Native editor failed to initialize');
      if(e.layout)api().restore(e.layout);
      const doc=frame.contentDocument, inspector=doc.getElementById('pv-style-panel');
      for(const section of inspector.querySelectorAll('.pv-style-grid section')){
        const heading=section.querySelector('h4');if(!heading)continue;
        const details=doc.createElement('details'),summary=doc.createElement('summary');
        summary.textContent=heading.textContent;heading.remove();details.append(summary);
        while(section.firstChild)details.append(section.firstChild);
        details.open=summary.textContent==='Residue labels';section.append(details);
      }
      const observer=new frame.contentWindow.ResizeObserver(()=>requestAnimationFrame(view));
      observer.observe(doc.getElementById('pv-stage'));
      new frame.contentWindow.MutationObserver(view).observe(inspector,{attributes:true,attributeFilter:['style']});
      const records=doc.getElementById('pv-interaction-records'), toggle=doc.getElementById('pv-interaction-toggle');
      doc.getElementById('pv-wrap').append(records);
      const syncRecords=()=>{const expanded=records.classList.contains('open');toggle.textContent=expanded?'Hide':'Interactions';toggle.title=expanded?'Hide interaction records':'Show interaction records';toggle.setAttribute('aria-label',toggle.title);frame.contentWindow.requestAnimationFrame(view)};
      toggle.addEventListener('click',()=>{data.interactionsOpen=records.classList.contains('open');syncRecords()});
      if((data.interactionsOpen??(frame.clientWidth>=900))&&!records.classList.contains('open'))toggle.click();
      syncRecords();
      doc.addEventListener('keydown',navigateKey);view();resolve();
    }catch(err){reject(err)}};
    frame.srcdoc=data.template.replace('__PANLIGRA_SCENE__',()=>safeJSON(e.scene));
  });
}
async function show(i,save=true){
  if(busy)return;busy=true;refresh();
  try{if(save&&ready)capture();ready=false;current=i;await openEditor(entries[current]);ready=true;}
  catch(e){$('status').textContent=e.message;busy=false;refresh(e.message);return;}
  busy=false;refresh();view();
}
function download(name,blob){const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
let ribbonCollapsed=!!data.ribbonCollapsed;
function setRibbon(collapsed){
  ribbonCollapsed=collapsed;
  document.querySelector('header').classList.toggle('ribbon-collapsed',collapsed);
  $('ribbonToggle').setAttribute('aria-expanded',String(!collapsed));
  $('ribbonToggle').textContent=collapsed?'▾ Show ribbon':'▴ Hide ribbon';
  requestAnimationFrame(view);
}
$('ribbonToggle').onclick=()=>setRibbon(!ribbonCollapsed);
setRibbon(ribbonCollapsed);
let sizeRatio=1;
$('figsize').onclick=()=>{const g=api().figureSize();$('figw').value=g.width;$('figh').value=g.height;sizeRatio=g.width/g.height;$('sizeDialog').showModal()};
$('figw').oninput=()=>{if($('lockratio').checked)$('figh').value=Math.round(Number($('figw').value)/sizeRatio)};
$('figh').oninput=()=>{if($('lockratio').checked)$('figw').value=Math.round(Number($('figh').value)*sizeRatio)};
function applySize(all){try{const w=Number($('figw').value),h=Number($('figh').value);api().setFigureSize(w,h);capture();if(all)for(const e of entries){const layout=e.layout||copy(e.scene);layout.batchFigureSize={width:w,height:h};e.layout=layout;e.svg=null} $('sizeDialog').close();refresh('Export figure size: '+w+' × '+h+' px'+(all?' (all complexes)':''));}catch(e){alert(e.message)}}
$('applysize').onclick=()=>applySize(false);$('applysizeall').onclick=()=>applySize(true);
$('fit').onclick=()=>{fit=true;zoom=1;view()};
$('minus').onclick=()=>{fit=false;zoom=Math.max(.25,zoom/1.2);view()};
$('plus').onclick=()=>{fit=false;zoom=Math.min(4,zoom*1.2);view()};
$('toggle3d').onclick=()=>{show3d=!show3d;view();frame.contentWindow.dispatchEvent(new Event('resize'))};
window.addEventListener('resize',view);
function navigateKey(e){if(!e.altKey||e.ctrlKey||e.metaKey||e.target?.matches?.('input,select,textarea'))return;if(e.key==='PageDown'&&!busy&&current<entries.length-1){e.preventDefault();show(current+1)}if(e.key==='PageUp'&&!busy&&current>0){e.preventDefault();show(current-1)}}
window.addEventListener('keydown',navigateKey);
$('prev').onclick=()=>show(current-1);$('next').onclick=()=>show(current+1);$('pick').onchange=()=>show(Number($('pick').value));
$('approve').onclick=()=>{try{capture();entries[current].done=true;if(current<entries.length-1)show(current+1,false);else refresh('Review complete. Use Save editable HTML to download your changes.');}catch(e){refresh(e.message)}};
$('global').onclick=()=>{
  try{capture();const style=api().style();
    for(const e of entries){
      const layout=e.layout||copy(e.scene);
      layout.style=layout.style||{};
      for(const key of ['residue','distance','interactions','interactionWidth','note','arrow'])if(style[key]!==undefined)layout.style[key]=copy(style[key]);
      e.layout=layout;e.svg=null;
    }
    api().applyStyle(style);capture();refresh('Global defaults applied; individual object overrides retained.');
  }catch(e){refresh(e.message)}
};
$('save').onclick=()=>{try{capture();data.index=current;data.ribbonCollapsed=ribbonCollapsed;const root=document.documentElement.cloneNode(true);
  root.querySelector('#editor').removeAttribute('srcdoc');
  root.querySelector('#batch-data').textContent=safeJSON(data);
  download('PanLigra_batch_edited.html',new Blob(['<!doctype html>'+root.outerHTML],{type:'text/html;charset=utf-8'}));
  refresh('Editable HTML saved.');
}catch(e){refresh(e.message)}};
// ZIP store method, CRC32 and central directory; no external dependency.
function zip(files){
 const enc=new TextEncoder(), chunks=[], central=[];let offset=0,cs=0;if(files.length>65535)throw Error('ZIP entry limit exceeded');
 function header(n){return new Uint8Array(n)}
 function put(a,i,v,n=4){const d=new DataView(a.buffer);n===2?d.setUint16(i,v,true):d.setUint32(i,v>>>0,true)}
 function crc(a){let c=0xffffffff;for(const b of a){c^=b;for(let k=0;k<8;k++)c=(c>>>1)^((c&1)?0xedb88320:0)}return (c^0xffffffff)>>>0}
 for(const [name,txt] of files){
  const fn=enc.encode(name),body=typeof txt==='string'?enc.encode(txt):txt,sum=crc(body),h=header(30),z=header(46);
  put(h,0,0x04034b50);put(h,4,20,2);put(h,6,0x800,2);put(h,14,sum);put(h,18,body.length);put(h,22,body.length);put(h,26,fn.length,2);
  put(z,0,0x02014b50);put(z,4,20,2);put(z,6,20,2);put(z,8,0x800,2);put(z,16,sum);put(z,20,body.length);put(z,24,body.length);put(z,28,fn.length,2);put(z,42,offset);
  if(offset+h.length+fn.length+body.length>0xffffffff)throw Error('ZIP size limit exceeded');
  chunks.push(h,fn,body);central.push(z,fn);offset+=h.length+fn.length+body.length;cs+=z.length+fn.length;
 }
 const end=header(22);put(end,0,0x06054b50);put(end,8,files.length,2);put(end,10,files.length,2);put(end,12,cs);put(end,16,offset);return new Blob([...chunks,...central,end],{type:'application/zip'});
}
$('export').onclick=()=>$('batchExportDialog').showModal();
$('runBatchExport').onclick=async()=>{
 const formats={svg:$('outSvg').checked,png:$('outPng').checked,pdf:$('outPdf').checked},scale=Number($('batchScale').value);
 if(!Object.values(formats).some(Boolean)){alert('Select an export format.');return;}
 $('batchExportDialog').close();
 if(busy)return;busy=true;refresh();const start=current;
 try{capture();const files=[];
  for(let i=0;i<entries.length;i++){const e=entries[i];await openEditor(e);e.svg=api().svg();const name=String(i+1).padStart(3,'0')+'_'+e.id.replace(/[^a-zA-Z0-9_.-]/g,'_');if(formats.svg)files.push([name+'.svg',e.svg]);if(formats.png)files.push([name+'.png',new Uint8Array(await (await api().png(scale)).arrayBuffer())]);if(formats.pdf)files.push([name+'.pdf',new Uint8Array(await (await api().pdf(scale)).arrayBuffer())]);files.push([name+'.panligra.json',JSON.stringify(api().snapshot(),null,2)]);$('status').textContent='Exporting '+(i+1)+' / '+entries.length;}
  files.push(['batch_report.json',JSON.stringify({failures:data.failures,entries:entries.map(e=>({id:e.id,done:e.done,provenance:e.provenance}))},null,2)]);
  download('PanLigra_figures.zip',zip(files));
 }catch(e){alert('Export failed: '+e.message)}
 finally{try{await openEditor(entries[start]);}finally{busy=false;refresh();view();}}
};
show(current,false);
</script></html>"""

def export_html(entries, output, failures=None, *, offline=True):
    """Build one editable HTML from native PanLigra scene dictionaries."""
    entries = list(entries)
    if not entries:
        raise ValueError("No successful complexes to export")
    if len({e["id"] for e in entries}) != len(entries):
        raise ValueError("Complex IDs must be unique")
    template = (ROOT / "editor.html").read_text(encoding="utf-8")
    marker = "})();"
    pos = template.rfind(marker)
    if pos < 0 or "__PANLIGRA_SCENE__" not in template:
        raise RuntimeError("Incompatible native editor")
    template = template[:pos] + BRIDGE + template[pos:]
    template = template.replace("</style>", BATCH_EDITOR_CSS + "</style>", 1)
    # The original drawing and editor coordinate system remain intact. Only
    # the exported page changes, with uniform scaling and centered margins.
    template = template.replace("function exportCanvasGeometry(){", "function originalCanvasGeometry(){", 1)
    template = template.replace("function scaledExportGeometry(){", "function exportCanvasGeometry(){return state.batchFigureSize || originalCanvasGeometry();}\nfunction scaledExportGeometry(){", 1)
    template = template.replace("function sceneSvg(){const g=exportCanvasGeometry()", "function sceneSvg(){const g=originalCanvasGeometry()", 1)
    template = template.replace("function sceneSvg(){", "function originalSceneSvg(){", 1)
    template = template.replace("function originalSceneSvg(){", EXPORT_SIZE_JS + "\nfunction originalSceneSvg(){", 1)
    if offline:
        template = re.sub(r'<script\s+src="https?://[^"]+"\s*></script>', "", template)
    payload = {"template": template, "entries": entries, "failures": failures or [], "index": 0, "offline": offline}
    output = Path(output)
    logo_path = ROOT / "assets" / "panligra_logo_icon.png"
    logo = "data:image/png;base64," + base64.b64encode(logo_path.read_bytes()).decode("ascii") if logo_path.is_file() else ""
    version = (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()
    html = SHELL.replace("__BATCH_LOGO__", logo, 1).replace("__BATCH_VERSION__", version, 1)
    output.write_text(html.replace("__BATCH_DATA__", _json(payload), 1), encoding="utf-8")
    return output

def compact_batch_annotations(scene):
    """Place presentation labels using their actual rendered footprints."""
    import math
    width, height = scene["width"], scene["height"]
    style = scene["style"]
    rs, ds = style["residue"], style["distance"]
    rs["fontSize"] = min(rs["fontSize"], 16)
    rs["nodeSize"] = min(rs["nodeSize"], 48)
    ds["fontSize"] = min(ds["fontSize"], 12)
    occupied = []
    for a in scene["atoms"]:
        occupied.append((a["x"], a["y"], 20, 20))
    legend = scene.get("legend")
    if legend:
        occupied.append((legend["x"], legend["y"], legend["w"], legend["h"] + 12))
    def place(o, w, h):
        x, y = o["x"], o["y"]
        def clear(px, py):
            return (w/2+6 <= px <= width-w/2-6 and h/2+6 <= py <= height-h/2-6
                    and all(abs(px-bx) >= (w+bw)/2+4 or abs(py-by) >= (h+bh)/2+4
                            for bx, by, bw, bh in occupied))
        candidates = [(x,y)]
        for radius in range(10, 401, 10):
            candidates.extend((x+radius*math.cos(k*math.pi/12), y+radius*math.sin(k*math.pi/12)) for k in range(24))
        for px, py in candidates:
            if clear(px,py):
                o["x"], o["y"] = px, py
                break
        occupied.append((o["x"],o["y"],w,h))
    for o in scene["labels"]:
        o["fontSize"] = rs["fontSize"]
        o["nodeSize"] = rs["nodeSize"]
        place(o, rs["nodeSize"], rs["nodeSize"])
        o["leaderVisible"] = math.hypot(o["x"]-o["anchorX"], o["y"]-o["anchorY"]) > 26
    for o in scene["distances"]:
        ratio = ds["fontSize"] / max(1, o["fontSize"])
        o["fontSize"] = ds["fontSize"]
        o["w"] *= ratio
        o["h"] *= ratio
        place(o, o["w"]+8, o["h"]+6)
    return scene

def analyze_complex(path, site=None, *, width=1200, height=850, ligand_formal_charge=None):
    # Import RDKit before PLIP/Open Babel, matching the native application.
    from rdkit import Chem
    from plip_compat import ensure_inchikey_support
    ensure_inchikey_support()
    from plip.structure.preparation import PDBComplex
    from utils import plip_2d_interactions
    from interactive_engine import build_editor_scene
    from interaction_3d import build_3d_interaction_segments
    from interaction_quality import tetrahedral_geometry, annotate_contact_quality
    path = Path(path).resolve()
    if not site:
        mol = PDBComplex()
        mol.load_pdb(str(path))
        sites = [x.strip() for x in str(mol).splitlines()[1:]
                 if x.strip() and x.split(":")[0] not in {"ARN","ASH","GLH","LYN","HIE","HIP","SO4","PO4","HOH","WAT"}]
        if len(sites) != 1:
            raise ValueError(f"Expected exactly one eligible site; specify site explicitly: {sites}")
        site = sites[0]
    with tempfile.TemporaryDirectory(prefix="panligra_batch_") as tmp:
        analysis = plip_2d_interactions(str(path), site, save_files=False, save_pymol=False,
                                       canvas_height=height, canvas_width=width, output_dir=tmp,
                                       ligand_formal_charge=ligand_formal_charge)
        scene, _ = build_editor_scene(str(path), site, width=width, height=height,
                                      base_svg=None, analysis=analysis,
                                      ligand_formal_charge=ligand_formal_charge)
        scene["threeDStructure"] = Path(analysis["file_prot"]).read_text(encoding="utf-8", errors="replace")
        scene["threeDInteractions"] = build_3d_interaction_segments(analysis["my_interactions"], scene)
        quality = annotate_contact_quality(scene)
        quality["tetrahedralSignedVolumes"] = tetrahedral_geometry(scene, scene["threeDStructure"])
        mapped = {r["id"] for r in scene["threeDInteractions"]}
        quality["unmappedDirectInteractionIds"] = [r["id"] for r in scene["interactions"]
            if r["type"] not in {"WB", "MC"} and r["id"] not in mapped]
    return compact_batch_annotations(scene)

def _source(path):
    path = Path(path)
    return {"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

def _optional_int(value, name):
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(str(value).strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc

def analyze_item(item):
    """Analyze a complete PDB or a selected pose from a docking PDBQT."""
    path, receptor, ligand = (item.get(key) for key in ("path", "receptor", "ligand"))
    site = item.get("site") or None
    if path:
        if receptor or ligand or item.get("pose") not in (None, "") or item.get("formal_charge") not in (None, ""):
            raise ValueError("Use either path or receptor/ligand with optional pose/formal_charge.")
        if Path(path).suffix.lower() != ".pdb":
            raise ValueError("Complete complexes must be PDB; for PDBQT provide receptor and ligand.")
        scene = analyze_complex(path, site)
        return scene, {"mode": "pdb", "complex": _source(path), "site": scene.get("site", site)}
    if not receptor or not ligand:
        raise ValueError("Provide both receptor and ligand for a PDBQT docking input.")
    from pdbqt_preparation import (_build_pdbqt_complex, _pdbqt_pose_formal_charge, _pose_scores)
    pose = _optional_int(item.get("pose"), "pose")
    pose = 1 if pose is None else pose
    scores = _pose_scores(ligand)
    if not 1 <= pose <= len(scores):
        raise ValueError(f"Pose {pose} is outside the available range (1–{len(scores)}).")
    charge = _optional_int(item.get("formal_charge"), "formal_charge")
    if charge is None:
        charge = _pdbqt_pose_formal_charge(ligand, pose - 1)
        if charge is None:
            raise ValueError("No valid REMARK SMILES for the selected pose; supply formal_charge in the manifest or --formal-charge on the CLI.")
        charge_source = "SMILES"
    else:
        charge_source = "explicit"
    # The shared docking preparation normalizes the selected ligand to LIG:Z:900.
    if site and site != "LIG:Z:900":
        raise ValueError("PDBQT docking inputs use the normalized binding site LIG:Z:900.")
    with tempfile.TemporaryDirectory(prefix="panligra_docking_") as tmp:
        combined, _ = _build_pdbqt_complex(receptor, ligand, Path(tmp), pose_index=pose-1)
        scene = analyze_complex(combined, "LIG:Z:900", ligand_formal_charge=charge)
        from pdbqt_preparation import _extract_pdbqt_models
        from interaction_quality import source_graph_quality
        block = _extract_pdbqt_models(ligand)[pose-1]
        match = re.search(r"^REMARK\s+SMILES\s+([^\r\n]+)", block, re.M | re.I)
        scene.setdefault("scientificData", {}).setdefault("qualityAudit", {})["sourceGraph"] = source_graph_quality(
            scene, match.group(1).strip() if match else None)
    return scene, {
        "mode": "pdbqt", "receptor": _source(receptor), "ligand": _source(ligand),
        "pose": pose, "pose_score_kcal_mol": scores[pose-1], "formal_charge": charge,
        "formal_charge_source": charge_source, "site": "LIG:Z:900",
    }

def batch(items, output, *, offline=True):
    """Items: id/path/site or id/receptor/ligand/pose/formal_charge dictionaries."""
    entries, failures = [], []
    seen = set()
    geometry_reference = {}
    for item in items:
        ident = str(item.get("id") or "").strip()
        if not ident or ident in seen:
            raise ValueError(f"Complex IDs must be nonempty and unique: {ident!r}")
        seen.add(ident)
        try:
            scene, provenance = analyze_item(item)
            quality = scene.get("scientificData", {}).get("qualityAudit", {})
            volumes = quality.get("tetrahedralSignedVolumes", {})
            if volumes:
                atom_names = {a["id"]: a["name"] for a in scene["atoms"]}
                graph = (tuple(sorted((a["name"], a["element"], a.get("formalCharge", 0)) for a in scene["atoms"])),
                         tuple(sorted((tuple(sorted((atom_names[b["a"]], atom_names[b["b"]]))), b["order"], b.get("aromatic", False))
                                      for b in scene["bonds"])))
                reference_id, reference = geometry_reference.setdefault(graph, (ident, volumes))
                quality["relativeTetrahedralReference"] = reference_id
                quality["relativeTetrahedralSignChanges"] = sorted(k for k in volumes.keys() & reference.keys()
                    if abs(volumes[k]) > 0.1 and abs(reference[k]) > 0.1 and volumes[k]*reference[k] < 0)
            entries.append({"id": ident, "scene": scene, "provenance": provenance})
        except Exception as exc:
            failures.append({"id": ident, "path": str(item.get("path") or item.get("ligand") or ""),
                             "error": str(exc)})
            print(f"[FAILED] {ident}: {exc}", flush=True)
    report = Path(str(output) + ".report.json")
    report.write_text(json.dumps({"successful": [e["id"] for e in entries],
                                  "inputs": [{"id": e["id"], **e["provenance"],
                                              "qualityAudit": e["scene"].get("scientificData", {}).get("qualityAudit", {})}
                                             for e in entries],
                                  "failures": failures}, indent=2), encoding="utf-8")
    if not entries:
        print(f"No successful complexes. See {report}", flush=True)
        return failures
    export_html(entries, output, failures, offline=offline)
    return failures

def manifest_items(manifest):
    manifest = Path(manifest)
    with manifest.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "id" not in reader.fieldnames:
            raise ValueError("Manifest must include an id column.")
        items = list(reader)
    for item in items:
        for key in ("path", "receptor", "ligand", "site"):
            value = (item.get(key) or "").strip()
            item[key] = manifest.parent / value if value and key != "site" else value or None
    return items

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input", type=Path, help="PDB complex(s), or PDBQT ligand file/directory when --receptor is provided")
    inputs.add_argument("--manifest", type=Path, help="CSV with id,path,site or id,receptor,ligand,pose,formal_charge")
    parser.add_argument("--receptor", type=Path, help="Shared PDB or PDBQT receptor for --input docking ligands")
    parser.add_argument("--pose", type=int, help="1-based docking pose (default 1)")
    parser.add_argument("--formal-charge", type=int, help="Total ligand formal charge; otherwise inferred from REMARK SMILES")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--online", action="store_true", help="Retain external 3D/PDF libraries")
    args = parser.parse_args()
    if not args.receptor and (args.pose is not None or args.formal_charge is not None):
        parser.error("--pose and --formal-charge require --receptor; use manifest columns for per-complex settings.")
    if args.manifest:
        if args.receptor:
            parser.error("--receptor is only used with --input; specify receptor in the manifest.")
        try:
            items = manifest_items(args.manifest)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    else:
        suffix = ".pdbqt" if args.receptor else ".pdb"
        paths = ([args.input] if args.input.is_file() and args.input.suffix.lower() == suffix
                 else sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() == suffix)
                 if args.input.is_dir() else [])
        if args.receptor:
            receptor = args.receptor.resolve()
            paths = [p for p in paths if p.resolve() != receptor]
            items = [{"id": p.stem, "receptor": args.receptor, "ligand": p,
                      "pose": args.pose, "formal_charge": args.formal_charge} for p in paths]
        else:
            items = [{"id": p.stem, "path": p} for p in paths]
    if not items:
        parser.error("No matching complexes or docking ligands found.")
    failures = batch(items, args.output, offline=not args.online)
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())

