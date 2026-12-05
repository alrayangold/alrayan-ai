(function(){
const W=3508,H=2480;
function wrap(ctx,text,y,size,max=2700){ctx.font=`${size}px Tahoma,Arial,sans-serif`;let words=String(text).split(' '),line='',rows=[];for(let w of words){let n=line?line+' '+w:w;if(ctx.measureText(n).width>max&&line){rows.push(line);line=w;}else line=n;}if(line)rows.push(line);for(let l of rows){ctx.fillText(l,W/2,y);y+=size*1.5;}return y;}
window.drawCertificate=function(canvas,r,preview=false){
canvas.width=W;canvas.height=H;let c=canvas.getContext('2d'),cfg=r.config||{},g=cfg.accent||'#d8b25c';
c.fillStyle='#0b1019';c.fillRect(0,0,W,H);
let grad=c.createRadialGradient(W/2,H/2,50,W/2,H/2,2100);grad.addColorStop(0,'#202532');grad.addColorStop(1,'#080c13');c.fillStyle=grad;c.fillRect(0,0,W,H);
c.strokeStyle=g;c.lineWidth=6;c.strokeRect(88,88,W-176,H-176);c.lineWidth=2;c.strokeRect(112,112,W-224,H-224);c.strokeRect(145,145,W-290,H-290);
c.globalAlpha=.22;for(let j=0;j<12;j++){c.beginPath();for(let x=150;x<=W-150;x+=8){let y=184+j*7+Math.sin(x/36+j*.3)*17;x===150?c.moveTo(x,y):c.lineTo(x,y);}c.stroke();c.beginPath();for(let x=150;x<=W-150;x+=8){let y=H-184-j*7+Math.sin(x/36+j*.3)*17;x===150?c.moveTo(x,y):c.lineTo(x,y);}c.stroke();}c.globalAlpha=1;
for(let x of [190,W-190])for(let y of [190,H-190]){c.save();c.translate(x,y);for(let a=0;a<8;a++){c.rotate(Math.PI/4);c.strokeRect(-42,-42,84,84);}c.restore();}
c.textAlign='center';c.textBaseline='middle';c.direction='rtl';c.fillStyle=g;
wrap(c,'الريان AI',355,94);wrap(c,cfg.tagline||'يلا نتعلم',488,54);
wrap(c,cfg.title||'شهادة إتمام وتقدير',730,139);
c.strokeStyle=g;c.lineWidth=2;c.beginPath();c.moveTo(1050,848);c.lineTo(2458,848);c.stroke();
c.fillStyle='#e9e4d7';wrap(c,'تُمنح هذه الشهادة إلى',986,62);c.fillStyle=g;let ny=wrap(c,r.name||'اسم المتعلّم',1165,106,2800);
c.fillStyle='#e9e4d7';let by=wrap(c,cfg.body||'تقديرًا لاجتهاده وإتمامه التدريبات التعليمية في',Math.max(1360,ny+70),54);
c.fillStyle='#ffffff';wrap(c,r.course||'تعلّم بايثون',by+100,75);
c.fillStyle=g;wrap(c,cfg.issuer||'صادرة من الريان AI',1760,59);
c.save();c.translate(W/2,1990);c.strokeStyle=g;c.lineWidth=4;for(let rad of [125,112,91]){c.beginPath();c.arc(0,0,rad,0,Math.PI*2);c.stroke();}for(let a=0;a<32;a++){let t=a*Math.PI/16;c.beginPath();c.moveTo(117*Math.cos(t),117*Math.sin(t));c.lineTo(125*Math.cos(t),125*Math.sin(t));c.stroke();}c.fillStyle=g;c.font='bold 36px Arial';c.fillText('الريان AI',0,-18);c.font='27px Tahoma';c.fillText('إتمام وتقدير',0,32);c.restore();
c.fillStyle='#d9d3c6';wrap(c,cfg.seal||'وكالة الريان جولد بلس | التقني محمد ياسر محمد',2183,42);
c.direction='ltr';c.font='35px Arial';c.fillText((r.date||'YYYY-MM-DD')+'   |   '+(r.id||'نسخة معاينة غير صالحة للتحقق'),W/2,2273);
c.direction='rtl';c.font='29px Tahoma';c.fillStyle='#a8a99f';c.fillText('شهادة إتمام تعليمية صادرة من الوكالة، غير معتمدة أكاديميًا',W/2,2345);
if(preview){c.save();c.translate(W/2,H*0.70);c.rotate(-.22);c.globalAlpha=.09;c.fillStyle='#fff';c.font='bold 150px Tahoma';c.fillText('نموذج للمعاينة',0,0);c.restore();}
return canvas;
};
window.downloadCertPNG=async function(canvas){let blob=await new Promise(res=>canvas.toBlob(res,'image/png'));let arr=new Uint8Array(await blob.arrayBuffer());let chunk=new Uint8Array(21),dv=new DataView(chunk.buffer);dv.setUint32(0,9);chunk.set([112,72,89,115],4);dv.setUint32(8,11811);dv.setUint32(12,11811);chunk[16]=1;let crc=-1;for(let b of chunk.slice(4,17)){crc^=b;for(let k=0;k<8;k++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);}dv.setUint32(17,(crc^-1)>>>0);let png=new Blob([arr.slice(0,33),chunk,arr.slice(33)],{type:'image/png'});saveBlob(png,'alrayan-certificate-300dpi.png');};
function saveBlob(b,n){let u=URL.createObjectURL(b),a=document.createElement('a');a.href=u;a.download=n;a.click();setTimeout(()=>URL.revokeObjectURL(u),15000);}
window.downloadCertPDF=function(canvas){if(!window.jspdf)throw Error('مكتبة PDF لم تتحمل، جرب تاني');let pdf=new window.jspdf.jsPDF({orientation:'landscape',unit:'mm',format:'a4'});pdf.addImage(canvas.toDataURL('image/jpeg',.97),'JPEG',0,0,297,210);pdf.save('alrayan-certificate.pdf');};
})();
