
const tg=window.Telegram?.WebApp;tg?.ready();tg?.expand();const initData=tg?.initData||"";const headers={"Content-Type":"application/json","X-Telegram-Init-Data":initData};let games=[];const GAME_ART={"PUBG Mobile":"/static/images/pubg-mobile.jpg?v=20261226112537","Free Fire":"/static/images/free-fire.jpg?v=20261226112537","Mobile Legends":"/static/images/mobile-legends.jpg?v=20261226112537","Roblox":"/static/images/roblox.jpg?v=20261226112537","Steam":"/static/images/steam.jpg?v=20261226112537","Telegram":"/static/images/telegram-stars.jpg?v=20261226112537"};
function art(g){return GAME_ART[g]||""}

const fallback=[{id:"pubg_uc_60",game:"PUBG Mobile",title:"60 UC",price_uzs:15000,input:"Player ID"},{id:"freefire_100",game:"Free Fire",title:"100 Diamonds",price_uzs:18000,input:"Player ID"},{id:"ml_86",game:"Mobile Legends",title:"86 Diamonds",price_uzs:20000,input:"User ID + Zone ID"},{id:"roblox_topup",game:"Roblox",title:"Robux top-up",price_uzs:50000,input:"Username / product details"},{id:"steam_wallet",game:"Steam",title:"Wallet top-up",price_uzs:100000,input:"Account region"},{id:"telegram_stars",game:"Telegram",title:"Stars",price_uzs:25000,input:"Supported Telegram flow"}];let catalog=[],cart=[],selected=null,selectedGame="Barchasi";const money=n=>new Intl.NumberFormat("uz-UZ").format(Number(n||0))+" UZS";const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function msg(s){let e=document.getElementById("toast");e.textContent=s;e.classList.add("show");setTimeout(()=>e.classList.remove("show"),2500)}
function go(id){document.querySelectorAll(".page").forEach(x=>x.classList.remove("active"));document.getElementById(id).classList.add("active");document.querySelectorAll(".nav").forEach((x,i)=>x.classList.toggle("active",["home","catalog","orders","profile","cart"][i]===id));if(id==="orders")loadOrders();if(id==="cart")renderCart();if(id==="profile")loadProfile();window.scrollTo(0,0)}

function renderHomeRows(){
 const root=document.getElementById("homeDonations");
 if(!root)return;
 const groups=new Map();
 const classify=p=>{
  const t=(p.title||"").toLowerCase();
  if(/wow\s*coins?/.test(t))return {key:"wow",label:"WOW Coins",rank:4};
  if(/premium|prime|battle pass|elite pass|strike pass/.test(t))return {key:"premium",label:"Premium va Pass",rank:3};
  if(/\buc\b/.test(t))return {key:"uc",label:"UC paketlari",rank:0};
  if(/diamond|diamonds|gem|gems/.test(t))return {key:"diamonds",label:"Diamond va Gems",rank:0};
  if(/coin|points|credit|robux|star/.test(t))return {key:"currency",label:"Oyin valyutalari",rank:1};
  return {key:"other",label:"Boshqa donatlar",rank:2};
 };
 for(const p of catalog){
  const c=classify(p);
  const key=p.game+"::"+c.key;
  if(!groups.has(key))groups.set(key,{game:p.game,...c,items:[]});
  groups.get(key).items.push(p);
 }
 const rows=[...groups.values()].sort((a,b)=>a.rank-b.rank||a.game.localeCompare(b.game));
 root.innerHTML=rows.map(g=>`
  <section class="donation-group">
   <h3 class="donation-group-title">${groupSymbol(g.key)} ${esc(g.game)} ? ${esc(g.label)}</h3>
   <div class="donation-track">
    ${g.items.map(p=>`<button class="donation-card" onclick="openProduct('${String(p.id).replace(/'/g,"&#39;")}')">
      <div class="dc-brand"><span class="dc-logo">${productLogo(p)}</span><span class="dc-game">${esc(p.game)}</span><i>${productSymbol(p)}</i></div>
      <div class="dc-title">${esc(p.title)}</div>
      <div class="dc-price">${money(p.price_uzs)}</div>
      <span class="dc-action">Xarid qilish</span>
     </button>`).join("")}
   </div>
  </section>`).join("");
}

function renderFeatured(){document.getElementById("featured").innerHTML=games.map(g=>{const p=catalog.find(x=>x.game===g);return `<button class="game" onclick="setGame('${esc(g)}')"><img src="${p?.logo_url||art(g)}" alt="${esc(g)}" onerror="this.style.display='none'"><div class="game-info"><strong>${esc(g)}</strong><small>Mahsulotlarni ko'rish</small></div></button>`}).join("")}
function renderGameBanner(){const el=document.getElementById("gameBanner");if(!el)return;if(selectedGame==="Barchasi"){el.style.display="none";el.innerHTML="";return}const p=catalog.find(x=>x.game===selectedGame);el.style.display="flex";el.innerHTML=`<img src="${p?.logo_url||art(selectedGame)}" alt="${esc(selectedGame)}" onerror="this.style.display='none'" ><div><strong>${esc(selectedGame)}</strong><small>${catalog.filter(x=>x.game===selectedGame).length} ta mahsulot ? faqat shu o'yin</small></div>`}
function setGame(g){selectedGame=g;const search=document.getElementById("search");if(search)search.value="";go("catalog");renderFilters();renderGameBanner();renderProducts()}
function renderFilters(){document.getElementById("filters").innerHTML=["Barchasi",...games].map(g=>`<button class="filter ${selectedGame===g?"active":""}" onclick="filterGame('${esc(g)}')">${esc(g)}</button>`).join("")}
function filterGame(g){selectedGame=g;renderFilters();renderGameBanner();renderProducts()}

function productSymbol(p){
 const t=(p.title||"").toLowerCase();
 const svg=(inside,bg="#302052")=>`<svg viewBox="0 0 64 64" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g" x2="1" y2="1"><stop stop-color="#c9a5ff"/><stop offset="1" stop-color="#7542c4"/></linearGradient></defs><rect x="2" y="2" width="60" height="60" rx="15" fill="${bg}"/><rect x="3" y="3" width="58" height="58" rx="14" fill="none" stroke="#d6b8ff" stroke-opacity=".35"/>${inside}</svg>`;
 if(/\buc\b/.test(t)) return svg(`<path d="M16 18v19c0 17 32 17 32 0V18" fill="none" stroke="url(#g)" stroke-width="7" stroke-linecap="round"/><text x="32" y="54" text-anchor="middle" font-size="13" font-weight="900" fill="white">UC</text>`);
 if(/wow\s*coins?/.test(t)) return svg(`<circle cx="32" cy="29" r="20" fill="#e6a92d" stroke="#ffe49a" stroke-width="3"/><circle cx="32" cy="29" r="14" fill="none" stroke="#9a6417" stroke-width="2"/><text x="32" y="35" text-anchor="middle" font-size="19" font-weight="900" fill="#754313">W</text><path d="M17 52h30" stroke="#f7d27b" stroke-width="4" stroke-linecap="round>`);
 if(/diamond|diamonds|gem|gems/.test(t)) return svg(`<path d="M10 24 22 10h20l12 14-22 31z" fill="#42d9ff" stroke="#c4f7ff" stroke-width="3"/><path d="m10 24 44 0M22 10l10 45 10-45M22 10l-12 14m42 0L42 10" fill="none" stroke="#e8fdff" stroke-width="2"/>`);
 if(/prime|premium/.test(t)) return svg(`<path d="m10 23 13 11 9-19 9 19 13-11-5 27H15z" fill="#f4c65e" stroke="#ffe9a4" stroke-width="3" stroke-linejoin="round"/><circle cx="32" cy="14" r="4" fill="#fff1b4"/><path d="M17 55h30" stroke="#f4c65e" stroke-width="4" stroke-linecap="round"/>`);
 if(/elite pass|battle pass|strike pass/.test(t)) return svg(`<path d="M17 9h30a5 5 0 0 1 5 5v36l-20-9-20 9V14a5 5 0 0 1 5-5" fill="#8c65dc" stroke="#d7c4ff" stroke-width="3"/><path d="m32 17 4 8 9 1-7 6 2 9-8-5-8 5 2-9-7-6 9-1z" fill="#ffe69b"/>`);
 if(/coin|token|points|credit/.test(t)) return svg(`<circle cx="32" cy="30" r="20" fill="#e9ae38" stroke="#ffe49a" stroke-width="3"/><circle cx="32" cy="30" r="13" fill="none" stroke="#9b681e" stroke-width="2"/><path d="M32 18v24m-7-17h11a5 5 0 0 1 0 10H27" fill="none" stroke="#fff0b9" stroke-width="3" stroke-linecap="round"/>`);
 if(/weekly|pack|purchase|material|emblem|level up/.test(t)) return svg(`<path d="M12 20 32 10l20 10v26L32 56 12 46z" fill="#8b5bd1" stroke="#d7bdff" stroke-width="3"/><path d="m12 20 20 11 20-11M32 31v25" fill="none" stroke="#eadcff" stroke-width="3"/><path d="m32 17 3 7 7 1-5 5 1 7-6-4-6 4 1-7-5-5 7-1z" fill="#ffe59a"/>`);
 return svg(`<path d="M14 22 32 12l18 10v22L32 54 14 44z" fill="#8255c6" stroke="#d8c2ff" stroke-width="3"/><path d="m14 22 18 11 18-11M32 33v21" fill="none" stroke="#e8d9ff" stroke-width="3"/><path d="M24 27h16" stroke="white" stroke-width="3" stroke-linecap="round"/>`);
}
function productLogo(p){
 return p.logo_url?`<img src="${esc(p.logo_url)}" alt="${esc(p.game||"O'yin")}" onerror="this.style.display='none'">`:`<span aria-hidden="true">??</span>`;
}
function groupSymbol(k){
 return ({uc:"??",diamonds:"??",currency:"??",premium:"??",wow:"??",other:"??"})[k]||"??";
}
function renderProducts(){let q=document.getElementById("search").value.toLowerCase();let arr=catalog.filter(p=>(selectedGame==="Barchasi"||p.game===selectedGame)&&(`${p.game} ${p.title}`).toLowerCase().includes(q));document.getElementById("products").innerHTML=arr.length?arr.map(p=>{const title=(p.title||"").toLowerCase();const token=productSymbol(p);return `<article class="product"><div class="product-icon">${token}</div><div class="product-main"><div class="product-game"><span class="mini-game-logo">${productLogo(p)}</span>${esc(p.game)}</div><div class="product-title">${esc(p.title)}</div><div class="product-price">${money(p.price_uzs)}</div></div><div class="actions"><button class="add" onclick="addCart('${p.id}')">Savatga</button><button class="buy" onclick="openProduct('${p.id}')">Tanlash</button></div></article>`}).join(""):'<div class="empty">Mahsulot topilmadi</div>'}
function addCart(id){let p=catalog.find(x=>x.id===id);if(!p)return;let old=cart.find(x=>x.id===id);old?old.qty++:cart.push({...p,qty:1});msg("Mahsulot savatga qoshildi")}
function openProduct(id){
selected=catalog.find(x=>x.id===id);
if(!selected)return;
const fields=Array.isArray(selected.fields)?selected.fields:[];
const form=fields.map((f,i)=>{
const key=String(f.key||("field_"+i));
const label=f.label?.uz||f.label?.en||key;
const placeholder=f.placeholder?.uz||f.placeholder?.en||"Ma'lumot kiriting";
const pattern=f.pattern?`pattern="${esc(f.pattern)}"`:"";
const required=f.required!==false;
return `<div class="field"><label for="order-field-${esc(key)}">${esc(label)}${required?' *':''}</label><input id="order-field-${esc(key)}" data-order-field="${esc(key)}" type="text" maxlength="160" placeholder="${esc(placeholder)}" ${required?'required':''} ${pattern} autocomplete="off"></div>`;
}).join("");
document.getElementById("detailPanel").innerHTML=`<div class="detail-image"><img src="${selected.logo_url||art(selected.game)}" alt="${esc(selected.game)}"></div><div class="product-game">${esc(selected.game)}</div><h2>${esc(selected.title)}</h2><div class="detail-price">${money(selected.price_uzs)}</div><div class="notice">Buyurtma ma'lumotlari tekshiriladi. Hozircha to'lov va avtomatik yetkazib berish ulanmagan.</div>${form||'<div class="notice">Kiritish maydonlari topilmadi.</div>'}<button class="primary wide" onclick="createOrder('${selected.id}')">Buyurtma yaratish</button><button class="secondary wide" style="margin-top:9px" onclick="addCart('${selected.id}');go('cart')">Savatga qo'shish</button>`;
go("detail");
}
async function api(url,options={}){if(!initData)throw Error("Mini Appni Telegram bot ichidan oching.");let r=await fetch(url,{...options,headers:{...headers,...(options.headers||{})}});let d={};try{d=await r.json()}catch{}if(!r.ok)throw Error(d.detail||"Server xatosi");return d}
async function createOrder(id){
const item=catalog.find(x=>x.id===id);
if(!item)return msg("Mahsulot topilmadi");
const fields={};
for(const f of (item.fields||[])){
const key=String(f.key||"");
const el=document.querySelector(`[data-order-field="${CSS.escape(key)}"]`);
if(!el)return msg("Kiritish maydoni topilmadi: "+key);
const value=el.value.trim();
if(f.required!==false&&!value)return msg((f.label?.uz||f.label?.en||key)+" maydonini to'ldiring");
if(value&&f.pattern){
try{if(!new RegExp(f.pattern).test(value))return msg("Kiritilgan ma'lumot formati noto'g'ri: "+(f.label?.uz||f.label?.en||key));}
catch(e){console.error("YuPay pattern xatosi",key,e);}
}
fields[key]=value;
}
const player=fields.player_id||Object.values(fields)[0]||"";
if(player.length<2)return msg("O'yin hisob ma'lumotini kiriting");
try{
const r=await api("/api/orders",{method:"POST",body:JSON.stringify({item_id:id,fields,player_id:player,payment_method:"stars"})});
msg("Buyurtma #"+r.order_id+" saqlandi. To'lov hali amalga oshirilmagan.");
go("orders");
}catch(e){msg(e.message);}
}
function renderCart(){let el=document.getElementById("cartItems");if(!cart.length){el.innerHTML='<div class="empty">Savat hozircha bosh</div>';document.getElementById("total").textContent=money(0);return}el.innerHTML=cart.map(p=>`<div class="line"><img src="${art(p.game)}"><div class="line-main">${esc(p.game)} В· ${esc(p.title)}<small>${p.qty} dona</small></div><b>${money(p.price_uzs*p.qty)}</b><button class="link" onclick="removeCart('${p.id}')">Ochirish</button></div>`).join("");document.getElementById("total").textContent=money(cart.reduce((s,p)=>s+p.price_uzs*p.qty,0))}
function removeCart(id){cart=cart.filter(p=>p.id!==id);renderCart()}
function checkout(){if(!cart.length)return msg("Savat bosh");if(cart.length>1)return msg("Hozircha mahsulotlarni bittadan rasmiylashtiring");openProduct(cart[0].id)}
async function loadOrders(){let el=document.getElementById("ordersList");el.textContent="Yuklanmoqda...";try{let rows=await api("/api/orders");el.innerHTML=rows.length?rows.map(o=>`<div class="line"><img src="${art(o.game)||art("PUBG Mobile")}"><div class="line-main">#${o.id} В· ${esc(o.game)} ${esc(o.title)}<small>${esc(o.player_id)}</small><span class="status">${esc(o.status)}</span></div><b>${money(o.amount)}</b></div>`).join(""):'<div class="empty">Buyurtmalar mavjud emas</div>'}catch(e){el.textContent=e.message}}
async function loadProfile(){try{let u=await api("/api/me"),name=[u.first_name,u.last_name].filter(Boolean).join(" ")||"Foydalanuvchi";document.getElementById("profileName").textContent=name;document.getElementById("username").textContent=u.username?"@"+u.username:"Telegram hisobi";document.getElementById("avatar").textContent=name[0].toUpperCase();document.getElementById("profileAvatar").textContent=name[0].toUpperCase();document.getElementById("topName").textContent=u.first_name||"Profil";document.getElementById("session").textContent="Tasdiqlangan"}catch(e){document.getElementById("session").textContent="Telegram orqali kiring"}}
async function init(){try{catalog=await api("/api/catalog");if(!Array.isArray(catalog))throw Error("Katalog formati noto'g'ri");games=[...new Set(catalog.map(p=>p.game))];}catch(e){catalog=[];games=[];msg("Katalog yuklanmadi: "+e.message)}renderFeatured();renderHomeRows();renderFilters();renderProducts();if(initData)loadProfile();else document.getElementById("session").textContent="Telegram orqali kiring"}init();

