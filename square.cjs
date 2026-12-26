const sharp=require('sharp'),fs=require('fs')
const src=process.env.SRC||'docs/photos',out='docs/square'
fs.mkdirSync(out,{recursive:true})
let bg
async function render(name){
const w=600,N=w*w,p=await sharp(src+'/'+name).removeAlpha().raw().toBuffer()
let a=new Uint8Array(N),q=new Int32Array(N),tail=0
function visit(i){
 if(i<0||i>=N||a[i])return
 let j=i*3
 if(Math.min(p[j],p[j+1],p[j+2])>=240){a[i]=1;q[tail++]=i}
}
visit(0)
for(let k=0;k<tail;k++){let i=q[k];visit(i+1);visit(i-1);visit(i+w);visit(i-w)}
let l=w,r=0,t=w,b=0,rgba=Buffer.alloc(N*4)
for(let i=0;i<N;i++)if(!a[i]){
 let x=i%w,y=i/w|0,j=i*3
 for(let c=0;c<3;c++)rgba[i*4+c]=p[j+c]
 rgba[i*4+3]=255
 if(Math.min(p[j],p[j+1],p[j+2])<211){l=Math.min(x,l);r=Math.max(x,r);t=Math.min(t,y);b=Math.max(b,y)}
}
if(r<=l||b<=t)throw Error(name)
l=Math.max(0,l-8);r=Math.min(599,r+8);t=Math.max(0,t-8);b=Math.min(599,b+8)
let {data,info:{width:W,height:H}}=await sharp(rgba,{raw:{width:w,height:w,channels:4}}).extract({left:l,top:t,width:r-l+1,height:b-t+1}).resize(730,620,{fit:'inside'}).png().toBuffer({resolveWithObject:true})
let bottom=Math.round(560+H*.165)
let s=Buffer.from(`<svg width="800" height="800"><ellipse cx="404" cy="${bottom-22}" rx="${W*.44}" ry="29" fill="#4a230b" opacity=".39"/><ellipse cx="400" cy="${bottom-14}" rx="${W*.33}" ry="12" fill="#341704" opacity=".52"/></svg>`)
let shadow=await sharp(s).blur(13).png().toBuffer()
await sharp(bg).composite([{input:shadow},{input:data,left:Math.round((800-W)/2),top:bottom-H}]).jpeg({quality:90}).toFile(out+'/'+name)
}
async function main(){
 bg=fs.readFileSync('kitchen.jpg')
 let xml=fs.readFileSync('docs/prom-photos.xml','utf8'),base='https://iamuastaff-spec.github.io/budpostach-feed/'
 let names=[...new Set([...xml.matchAll(/<image>[^<]+\/photos\/(\d+\.jpg)<\/image>/g)].map(m=>m[1]))]
 if(!names.length)throw Error('missing photos')
 for(let n of names)if(!fs.existsSync(out+'/'+n))await render(n)
 fs.writeFileSync('docs/prom-square.xml',xml.replaceAll('<image>'+base+'photos/','<image>'+base+'square/'))
}
main()
