const sharp=require('sharp'),fs=require('fs')
const src=process.env.SRC||'docs/photos',out='docs/premium'
fs.mkdirSync(out,{recursive:true})
const scenes=[], shadows=new Map()
function scene(c,id){
let choices=/^152303/.test(c)?[0,1]:['1506','152302','121250'].includes(c)?[8]:/^(151|15400|15401|1541)/.test(c)?[7]:/^(40501|406|40305|40502)/.test(c)?[6]:['152103','152208','15020801','6300406'].includes(c)?[2,3,2]:c=='152221'?[3,8]:/^15(2304|02)/.test(c)?[4,0,1]:[5,2,5,3]
return choices[id%choices.length]
}
async function render(name,cat){
const w=600,N=w*w,p=await sharp(src+'/'+name).removeAlpha().raw().toBuffer()
let a=new Uint8Array(N),q=new Int32Array(N),tail=0
function visit(i){
 if(i<0||i>=N||a[i])return
 let j=i*3
 if(Math.min(p[j],p[j+1],p[j+2])>=cutoff){a[i]=1;q[tail++]=i}
}
let min=255
for(let v of p)if(v<min)min=v
const cutoff=min>185?251:243
visit(0)
for(let k=0;k<tail;k++){let i=q[k];visit(i+1);visit(i-1);visit(i+w);visit(i-w)}
let l=w,r=0,t=w,b=0,rgba=Buffer.alloc(N*4)
for(let i=0;i<N;i++)if(!a[i]){
 let x=i%w,y=i/w|0,j=i*3
 for(let c=0;c<3;c++)rgba[i*4+c]=p[j+c]
 rgba[i*4+3]=255
 if(Math.min(p[j],p[j+1],p[j+2])<cutoff){l=Math.min(x,l);r=Math.max(x,r);t=Math.min(t,y);b=Math.max(b,y)}
}
// Keep enclosed highlights and remove isolated JPEG noise outside the silhouette.
for(let i=0;i<N;i++)if(!a[i]){
 let end=1;q[0]=i;a[i]=2
 for(let k=0;k<end;k++){
 let j=q[k]
 for(let v of [j-1,j+1,j-w,j+w])if(a[v]===0){a[v]=2;q[end++]=v}
 }
 if(end<65)for(let k=0;k<end;k++){a[q[k]]=1;rgba[4*q[k]+3]=0}
}
for(let i=0;i<N;i++)if(a[i]===2){
 let d=0
 for(let v of [-w,w,-1,1])for(let k=1;k<=4;k++)if(a[i+k*v]===1){d+=5-k;break}
 if(d){
 let light=Math.min(p[i*3],p[i*3+1],p[i*3+2])
 rgba[i*4+3]=255*Math.max(0,1-Math.min(1,d/4)*Math.min(1,Math.max(0,(light-(min>185?231:165))/(min>185?20:72))))
 }
}
if(r<=l||b<=t)throw Error(name)
l=Math.max(0,l-8);r=Math.min(599,r+8);t=Math.max(0,t-8);b=Math.min(599,b+8)
let {data,info:{width:W,height:H}}=await sharp(rgba,{raw:{width:w,height:w,channels:4}}).extract({left:l,top:t,width:r-l+1,height:b-t+1}).resize(556,624,{fit:'inside'}).png().toBuffer({resolveWithObject:true})
let bottom=Math.round(535+H*.19)
let s=Buffer.from(`<svg width="800" height="800"><ellipse cx="404" cy="${bottom-22}" rx="${W*.44}" ry="29" fill="#4a230b" opacity=".39"/><ellipse cx="400" cy="${bottom-14}" rx="${W*.33}" ry="12" fill="#341704" opacity=".52"/></svg>`)
let key=Math.round(W/25)+'/'+Math.round(bottom/10)
if(!shadows.has(key))shadows.set(key,await sharp(s).blur(13).png().toBuffer())
let shadow=shadows.get(key),bg=scenes[scene(cat,parseInt(name))][Math.floor(parseInt(name)/3)%2]
let flat=(cat==='152202'&&H>W*.8)||['152201','152206','152301','15230410','15230412','4050705','15230414','15230422','15230413'].includes(cat)||cat==='15230304'&&H>W*1.09
if(flat){
 let surface=scenes[9+parseInt(name)%4][0]
 let silhouette=await sharp(data).ensureAlpha().linear([0,0,0,0.42],[50,28,9,0]).png().toBuffer()
 let shade=await sharp({create:{width:800,height:800,channels:4,background:'#0000'}}).composite([{input:silhouette,left:Math.round((800-W)/2)+7,top:Math.round((800-H)/2)+13}]).png().toBuffer()
 shadow=await sharp(shade).blur(11).png().toBuffer()
 bg=surface;bottom=Math.round((800+H)/2)
}
await sharp(bg).composite([{input:shadow},{input:data,left:Math.round((800-W)/2),top:bottom-H}]).jpeg({quality:90}).toFile(out+'/'+name)
}
async function main(){
 for(let i=0;i<9;i++){
 scenes[i]=[]
 for(let k=0;k<2;k++){
 let size=k?318:350
 let img=sharp('grid.jpg').extract({left:i%3*362+(362-size)/2,top:Math.floor(i/3)*482+Math.round((482-size)*.55),width:size,height:size}).resize(800)
 if(k)img=img.flop()
 scenes[i].push(await img.jpeg({quality:95}).toBuffer())
 }
}
 for(let i=0;i<4;i++)scenes.push([await sharp('flat.jpg').extract({left:i%2*627+8,top:Math.floor(i/2)*627+8,width:609,height:609}).resize(800).jpeg({quality:95}).toBuffer()])
 let xml=fs.readFileSync('docs/prom-photos.xml','utf8'),base='https://iamuastaff-spec.github.io/budpostach-feed/'
 let names=[...new Set([...xml.matchAll(/<image>[^<]+\/photos\/(\d+\.jpg)<\/image>/g)].map(m=>m[1]))]
 if(!names.length)throw Error('missing photos')
 let cats={}
 for(let item of xml.split('<item ').slice(1)){
 let m=item.match(/photos\/(\d+\.jpg)/)
 if(m)cats[m[1]]=item.match(/<categoryId>(\d+)/)[1]
 }
 for(let n of names)if((!process.env.TEST||process.env.TEST.split(",").includes(n.split(".")[0]))&&!fs.existsSync(out+'/'+n))await render(n,cats[n])
 let result=xml.replace(/<image>https:\/\/iamuastaff-spec\.github\.io\/budpostach-feed\/photos\/(\d+\.jpg)<\/image>/g,(_,file)=>'<image>'+base+'premium/'+file+'</image>\n      <image>https://budpostach.osadchyvitalia.workers.dev/e/'+file+'</image>')
 if(!process.env.TEST)fs.writeFileSync('docs/prom-square.xml',result)
}
main()
