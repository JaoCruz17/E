/* Same-origin office window; no remote iframe or credential handoff. AGPL-3.0-or-later. */
(()=>{'use strict';
const dialog=document.getElementById('polyweather-window'),frame=document.getElementById('polyweather-frame');
let opener=null;
function open(event){opener=event?.currentTarget||document.getElementById('btn-polyweather');const menu=document.getElementById('vo-more-menu');if(menu)menu.hidden=true;document.getElementById('btn-more')?.setAttribute('aria-expanded','false');if(!frame.getAttribute('src'))frame.src='/polyweather/index.html?embedded=1';if(!dialog.open)dialog.showModal();}
for(const button of document.querySelectorAll('[data-polyweather-open]'))button.addEventListener('click',open);
document.getElementById('polyweather-close').addEventListener('click',()=>dialog.close());
dialog.addEventListener('close',()=>opener?.focus());
window.addEventListener('message',event=>{if(event.origin===location.origin&&event.source===frame.contentWindow&&event.data?.type==='polyweather:close'&&dialog.open)dialog.close();});
if(location.hash==='#terminal')open();
})();
