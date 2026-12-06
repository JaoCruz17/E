/* Original community portrait renderer. AGPL-3.0-or-later. No commercial sprites. */
(()=>{'use strict';
const defaults={skinTone:'#d4a574',hairColor:'#302b32',hairStyle:'short',shirtColor:'#739b86',pantsColor:'#35465c',eyeColor:'#263238',glasses:false,background:'#e2eadd'};
const hairStyles=['short','long','curly','spiky','bald'];
function validate(value){
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('Personagem inválido.');
 const result={...defaults};
 for(const key of ['skinTone','hairColor','shirtColor','pantsColor','eyeColor','background']){
  if(value[key]!==undefined&&!/^#[0-9a-f]{6}$/i.test(value[key]))throw Error('Cor inválida: '+key);
  if(value[key]!==undefined)result[key]=value[key];
 }
 if(value.hairStyle!==undefined&&!hairStyles.includes(value.hairStyle))throw Error('Cabelo inválido.');
 if(value.glasses!==undefined&&typeof value.glasses!=='boolean')throw Error('Óculos inválidos.');
 result.hairStyle=value.hairStyle||defaults.hairStyle;result.glasses=value.glasses===true;return result;
}
function draw(canvas,value){const a=validate(value),ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
 ctx.clearRect(0,0,w,h);ctx.save();ctx.scale(w/128,h/128);ctx.imageSmoothingEnabled=false;
 ctx.fillStyle=a.background;ctx.fillRect(0,0,128,128);
 ctx.fillStyle='#00000018';ctx.beginPath();ctx.ellipse(64,117,29,5,0,0,Math.PI*2);ctx.fill();
 const rect=(color,x,y,w,h)=>{ctx.fillStyle=color;ctx.fillRect(x,y,w,h);};
 if(a.hairStyle==='long')rect(a.hairColor,39,24,50,53);
 rect(a.pantsColor,47,89,15,24);rect(a.pantsColor,67,89,15,24);
 rect('#27322e',43,110,20,7);rect('#27322e',66,110,20,7);
 rect(a.shirtColor,40,65,48,30);rect(a.shirtColor,31,68,12,22);rect(a.shirtColor,85,68,12,22);
 rect(a.skinTone,31,87,12,10);rect(a.skinTone,85,87,12,10);rect(a.skinTone,57,56,14,14);
 rect(a.skinTone,42,28,44,32);rect(a.skinTone,37,38,7,13);rect(a.skinTone,84,38,7,13);
 rect(a.eyeColor,50,42,5,5);rect(a.eyeColor,73,42,5,5);rect('#804f48',59,54,11,3);
 if(a.hairStyle!=='bald'){
  rect(a.hairColor,42,22,44,13);rect(a.hairColor,38,30,9,13);
  if(a.hairStyle==='short')rect(a.hairColor,79,30,7,9);
  if(a.hairStyle==='spiky')for(let i=0;i<5;i++)rect(a.hairColor,42+i*9,15+(i%2)*4,7,12);
  if(a.hairStyle==='curly')for(let i=0;i<5;i++){ctx.fillStyle=a.hairColor;ctx.beginPath();ctx.arc(42+i*10,26,8,0,Math.PI*2);ctx.fill();}
 }
 if(a.glasses){ctx.strokeStyle='#263238';ctx.lineWidth=2;ctx.strokeRect(47,39,14,11);ctx.strokeRect(68,39,14,11);ctx.beginPath();ctx.moveTo(61,43);ctx.lineTo(68,43);ctx.stroke();}
 rect('#ffffff66',61,72,6,4);ctx.restore();
}
window.CommunityPortraits=Object.freeze({defaults,hairStyles,validate,draw});
})();
