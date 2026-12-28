const {chromium}=require('playwright');const fs=require('fs');const A=require('path').join(__dirname,'../assets/');
(async()=>{const b=await chromium.launch();
const pg=async(u)=>{const c=await b.newContext({viewport:{width:412,height:892},deviceScaleFactor:3,locale:'es-ES',colorScheme:'light',reducedMotion:'reduce'});const p=await c.newPage();await p.clock.setFixedTime(new Date('2027-03-02T10:00:00'));await p.goto(u);await p.waitForTimeout(700);return p};
let p=await pg('http://localhost:8133/es/people/dalva-oliveira-1944/');
await p.addStyleTag({content:'.site-nav{visibility:hidden!important}'});
await p.screenshot({path:A+'pagina.png',fullPage:true,clip:{x:0,y:103,width:412,height:905}});
const s=p.locator('section.page-section');const sh=async(i,n)=>s.nth(i).screenshot({path:A+n+'.png',omitBackground:true});
await sh(1,'c-gustos');await sh(2,'c-amor');
await p.screenshot({path:A+'c-fotos.png',fullPage:true,clip:{x:20,y:2536,width:372,height:398}});
console.log(await p.evaluate(()=>{const o=[];const w=document.createTreeWalker(document.querySelectorAll('section.page-section')[1],4);let n;while(n=w.nextNode()){const r=document.createRange();r.selectNodeContents(n);for(const q of r.getClientRects())o.push([n.textContent.trim().slice(0,30),q.x-20,q.y,q.width,q.height].join('|'))}const t=document.querySelectorAll('section.page-section')[1].getBoundingClientRect();return o.join('\n')+'\nTOP '+t.y}));
p=await pg('http://localhost:8134/entrar/?lang=es');
await p.fill('#enter-name','Bento');await p.evaluate(()=>document.activeElement.blur());await p.screenshot({path:A+'clave.png'});
await p.fill('#enter-password','aaaaaaaa');await p.evaluate(()=>document.activeElement.blur());await p.screenshot({path:A+'clave-escrita.png'});
await b.close()})()
