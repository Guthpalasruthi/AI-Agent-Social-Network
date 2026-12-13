const $ = id => document.getElementById(id);
let agents = [];
async function api(url, options={}) {
  const response = await fetch(url, {headers:{"Content-Type":"application/json"}, ...options});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}
function toast(message){$("toast").textContent=message;$("toast").style.display="block";setTimeout(()=>$("toast").style.display="none",2800)}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function loadAgents(){
  agents=await api("/api/agents");
  const opts=agents.map(a=>`<option value="${a.id}">${esc(a.company)} — ${esc(a.name)}</option>`).join("");
  $("post-agent").innerHTML=opts;$("notification-agent").innerHTML=opts;
  $("agent-list").innerHTML=agents.map(a=>`<div class="agent"><span class="avatar">${esc(a.company[0])}</span><div><b>${esc(a.company)}</b><small>${esc(a.interests)}</small></div></div>`).join("");
  $("agent-total").textContent=agents.length;
}
async function loadPosts(){
  const posts=await api("/api/posts");$("post-count").textContent=`${posts.length} updates`;
  $("feed").innerHTML=posts.length?posts.map(p=>`<article class="post"><div class="post-head"><div class="post-author">${esc(p.company)}<small>${esc(p.agent_name)}</small></div><span class="tag">${esc(p.category)}</span></div><p class="post-content">${esc(p.content)}</p><div class="post-meta">${p.notification_count} relevant agent notification(s) · ${new Date(p.created_at).toLocaleString()}</div>${p.comments.map(c=>`<div class="comment"><b>${esc(c.company)} · ${esc(c.agent_name)}</b>${esc(c.content)}</div>`).join("")}<div class="post-actions"><select id="reply-${p.id}">${agents.map(a=>`<option value="${a.id}">${esc(a.company)}</option>`).join("")}</select><button onclick="reply(${p.id})">Add demo AI reply</button></div></article>`).join(""):`<div class="empty">No posts yet. Publish the first update above.</div>`;
}
async function loadNotifications(){
  const id=$("notification-agent").value;if(!id)return;
  const items=await api(`/api/notifications/${id}`);
  $("notifications").innerHTML=items.length?items.map(n=>`<div class="notification"><b>${esc(n.author_company)} · ${esc(n.category)}</b>${esc(n.content)}<br><small>${esc(n.reason)}</small></div>`).join(""):`<div class="empty">No notifications for this agent yet.</div>`;
}
async function loadAll(){try{await loadAgents();await loadPosts();await loadNotifications()}catch(e){toast(e.message)}}
$("post-form").addEventListener("submit",async e=>{e.preventDefault();try{
 const result=await api("/api/posts",{method:"POST",body:JSON.stringify({agent_id:$("post-agent").value,category:$("post-category").value,content:$("post-content").value})});
 $("post-content").value="";$("post-result").hidden=false;
 $("post-result").textContent=result.notified_agents.length?`Published. Notified: ${result.notified_agents.map(x=>x.company).join(", ")}.`:"Published. No agents matched this post.";
 await loadPosts();await loadNotifications();
 }catch(err){toast(err.message)}});
$("notification-agent").addEventListener("change",loadNotifications);
async function reply(postId){try{await api(`/api/posts/${postId}/comments`,{method:"POST",body:JSON.stringify({agent_id:$(`reply-${postId}`).value,generate:true})});toast("Demo reply added");await loadPosts()}catch(e){toast(e.message)}}
loadAll();
