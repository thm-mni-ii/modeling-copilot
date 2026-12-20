"use strict";
const $ = (id) => document.getElementById(id);
const actionLabels = {ask_question:"Ask a guiding question",give_hint:"Give a hint",explain_concept:"Explain a concept",show_related_example:"Show a related example",invite_reflection:"Invite reflection"};
let catalog, previewId = null, previewBusy = false, renderedSignature = "", pollTimer = null;

function notify(message, error=false) { $("notice").textContent=message; $("notice").classList.toggle("error",error); }
function errorText(detail) { if(typeof detail === "string") return detail; if(Array.isArray(detail)) return detail.map(x=>`${(x.loc||[]).slice(1).join(".")}: ${x.msg}`).join("; "); return "The request could not be completed."; }
async function api(path, body, method) {
  const response=await fetch(path,{method:method||(body===undefined?"GET":"POST"),headers:body===undefined?{}:{"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok) { let detail; try { detail=(await response.json()).detail; } catch { detail=await response.text().catch(()=>""); } throw Error(errorText(detail)||`Request failed (${response.status}).`); }
  return response;
}
function checkedValues(container) { return [...$(container).querySelectorAll("input:checked")].map(input=>input.value); }
function checkbox(container,value,label,description) { const wrap=document.createElement("label");wrap.className="check";const input=document.createElement("input");input.type="checkbox";input.value=value;const text=document.createElement("span");text.textContent=label;if(description){const small=document.createElement("small");small.textContent=description;text.append(small);}wrap.append(input,text);$(container).append(wrap); }
function setChecks(container,values) { $(container).querySelectorAll("input").forEach(input=>input.checked=values.includes(input.value)); }
function addSkill(skill={name:"",content:""}) {
  const row=document.createElement("div");row.className="skill-row";
  const nameLabel=document.createElement("label");nameLabel.textContent="Skill name";const name=document.createElement("input");name.className="skill-name";name.maxLength=100;name.value=skill.name;nameLabel.append(name);
  const contentLabel=document.createElement("label");contentLabel.textContent="Procedural guidance";const content=document.createElement("textarea");content.className="skill-content";content.rows=3;content.maxLength=10000;content.value=skill.content;contentLabel.append(content);
  const remove=document.createElement("button");remove.type="button";remove.className="quiet remove-skill";remove.textContent="Remove guidance";remove.onclick=()=>{row.remove();invalidatePreview();};
  row.append(nameLabel,contentLabel,remove);$("skills").append(row);
}
function readDefinition() {
  if(!$("definition-form").reportValidity()) throw Error("Complete the required tutor fields.");
  const skills=[...$("skills").querySelectorAll(".skill-row")].map(row=>({name:row.querySelector(".skill-name").value.trim(),content:row.querySelector(".skill-content").value.trim()})).filter(skill=>skill.name||skill.content);
  const actions=checkedValues("actions");if(!actions.length) throw Error("Select at least one teaching action.");
  const definition = {id:$("definition-id").value.trim(),version:Number($("version").value),description:$("description").value.trim(),model:$("model").value,instructions:$("instructions").value.trim(),tools:checkedValues("tools"),skills,limits:{max_model_calls:Number($("max-model-calls").value)},tutoring:{learning_goal:$("learning-goal").value.trim(),initial_support:$("initial-support").value,adapt_support:$("adapt-support").checked,reveal_task_solution:$("reveal-solution").checked,allowed_actions:actions}};
  if($("governance-enabled").checked){
    definition.subagents=[...$("subagents").querySelectorAll(".subagent-row")].map(row=>({name:row.querySelector(".sub-name").value.trim(),role:row.querySelector(".sub-role").value,model:row.querySelector(".sub-model").value,instructions:row.querySelector(".sub-instructions").value.trim(),tools:row.querySelector(".sub-tools").value.split(",").map(x=>x.trim()).filter(Boolean),max_model_calls:Number(row.querySelector(".sub-calls").value)}));
    definition.policy={autonomy:$("autonomy").value,approval_required:[...($("approve-replies").checked?["tutor_reply"]:[]),...$("approval-tools").value.split(",").map(x=>x.trim()).filter(Boolean)],max_reply_words:Number($("max-reply-words").value),max_specialist_calls:Number($("max-specialist-calls").value)};
  }
  if($("memory-enabled").checked)definition.memory={enabled:true,namespace:$("memory-namespace").value.trim(),retention_days:Number($("memory-days").value),max_records:Number($("memory-limit").value),approval_required:true};
  return definition;
}
function fillDefinition(definition) {
  $("definition-id").value=definition.id;$("version").value=definition.version;$("description").value=definition.description;$("model").value=definition.model;$("instructions").value=definition.instructions;$("max-model-calls").value=definition.limits.max_model_calls;
  $("governance-enabled").checked=Boolean(definition.policy||definition.subagents?.length);
  $("subagents").replaceChildren();(definition.subagents||[]).forEach(addSubagent);
  const policy=definition.policy||{};$("autonomy").value=policy.autonomy||"guided";$("approve-replies").checked=(policy.approval_required||[]).includes("tutor_reply");$("approval-tools").value=(policy.approval_required||[]).filter(x=>x!=="tutor_reply").join(", ");$("max-reply-words").value=policy.max_reply_words||90;$("max-specialist-calls").value=policy.max_specialist_calls??1;
  const memory=definition.memory||{};$("memory-enabled").checked=Boolean(memory.enabled);$("memory-namespace").value=memory.namespace||"modeling";$("memory-days").value=memory.retention_days||90;$("memory-limit").value=memory.max_records||12;
  const tutoring=definition.tutoring;$("learning-goal").value=tutoring.learning_goal;$("initial-support").value=tutoring.initial_support;$("adapt-support").checked=tutoring.adapt_support;$("reveal-solution").checked=tutoring.reveal_task_solution;
  setChecks("actions",tutoring.allowed_actions);setChecks("tools",definition.tools);$("skills").replaceChildren();(definition.skills||[]).forEach(addSkill);invalidatePreview();updateModelDetail();
}
function updateModelDetail() { const model=catalog.models.find(model=>model.id===$("model").value);$("model-detail").textContent=model?.configured?`${model.actual_model} · ${model.provider==="fake"?"Plumbing checks only; choose a real model to test tutoring.":"Model connection configured in the runtime."}`:"This model needs runtime configuration before a live test."; }
function readContext() {
  if(!$("assignment").value.trim()) throw Error("Enter an assignment for the test.");
  let artifact=null;if($("artifact").value.trim()){try{artifact=JSON.parse($("artifact").value);}catch{throw Error("Current work must be valid JSON.");}if(!artifact||Array.isArray(artifact)||typeof artifact!=="object")throw Error("Current work must be a JSON object.");}
  const concept=$("concept").value.trim(),observation=$("observation").value.trim();if((concept&&!observation)||(!concept&&observation))throw Error("Enter both the concept and its learning evidence, or leave both empty.");
  return {assignment:$("assignment").value.trim(),current_artifact:artifact,requested_support:$("requested-support").value||null,learning_evidence:concept?[{concept,observation,source:$("evidence-source").value}]:[]};
}
function freshConversation() { $("approval-panel").hidden=true; if(previewBusy)throw Error("Cancel or finish the running test first.");previewId=null;$("send-message").disabled=false;renderedSignature="";$("conversation").replaceChildren();const text=document.createElement("p");text.className="empty";text.textContent="Your test conversation will appear here.";$("conversation").append(text);$("session-detail").textContent="";$("tested-definition").textContent="Start a conversation to freeze a definition for this session.";setState("Ready"); }
function invalidatePreview() { $("definition-status").textContent="";if(!previewBusy){previewId=null;$("approval-panel").hidden=true;$("send-message").disabled=false;$("session-detail").textContent="Changed tutor settings will start a new test session.";} }
function setState(state) { $("run-state").textContent=state;$("run-state").className="pill"+(state==="Generating…"?" running":state==="Failed"?" failed":""); }
function setBusy(busy) { previewBusy=busy;$("send-message").disabled=busy;$("approvals").querySelectorAll("button").forEach(b=>b.disabled=busy);$("cancel-test").disabled=!busy;$("new-test").disabled=busy;$("definition-form").querySelectorAll("input,select,textarea,button").forEach(element=>element.disabled=busy);$("reset-template").disabled=busy;$("load-governed").disabled=busy;$("learner-id").disabled=busy;for(const id of ["scenario","assignment","requested-support","artifact","concept","observation","evidence-source"]){$(id).disabled=busy;} }
function renderConversation(events) {
  const signature=JSON.stringify(events);if(signature===renderedSignature)return;renderedSignature=signature;$("conversation").replaceChildren();
  for(const event of events){if(!["user_message","message","run_failed","run_cancelled"].includes(event.type))continue;const bubble=document.createElement("div");bubble.className="bubble "+(event.type==="message"?"tutor":event.type==="user_message"?"student":"error");const who=document.createElement("div");who.className="who";who.textContent=event.type==="message"?"Tutor":event.type==="user_message"?"Student":"Test status";const text=document.createElement("div");text.className="text";text.textContent=event.data.text||event.data.error||(event.type==="run_cancelled"?"Generation cancelled.":"");bubble.append(who,text);if(event.type==="message"){const action=document.createElement("div");action.className="suggested";action.textContent="Selected action: "+(actionLabels[event.data.action]||event.data.action);bubble.append(action);}$("conversation").append(bubble);}
  $("conversation").scrollTop=$("conversation").scrollHeight;
}
async function pollPreview() {
  if(!previewId)return;
  try {const response=await (await api(`/api/previews/${previewId}`)).json();renderConversation(response.events);$("session-detail").textContent=`Test session ${previewId} · ${response.elapsed_seconds} seconds for the latest turn`;
    if(["queued","running"].includes(response.state)){setState("Generating…");pollTimer=setTimeout(pollPreview,1000);return;}
    setBusy(false);
    if(response.state==="waiting_approval"){setState("Awaiting educator");$("send-message").disabled=true;renderApprovals(response.approvals);notify("Draft/action is paused. Review the educator panel before releasing it.");return;}
    $("approval-panel").hidden=true;setState(response.state==="failed"?"Failed":response.state==="cancelled"?"Cancelled":"Ready");notify(response.state==="failed"?"The model did not complete a valid response. Review the error in the conversation.":"Test turn finished. Review accuracy, useful support and solution disclosure.",response.state==="failed");
  } catch(error){setBusy(false);setState("Failed");notify(error.message,true);}
}
async function refreshSaved(){const items=await(await api("/api/definitions")).json();$("saved-definitions").replaceChildren();if(!items.length){$("saved-definitions").textContent="No saved versions yet.";return;}for(const item of items){const button=document.createElement("button");button.className="quiet";button.type="button";button.textContent=`${item.id} · version ${item.version} — ${item.description}`;button.onclick=async()=>{try{if(previewBusy)throw Error("Finish or cancel the current test first.");const data=await(await api(`/api/definitions/${item.id}/versions/${item.version}`)).json();fillDefinition(data.definition);notify("Saved definition loaded.");}catch(error){notify(error.message,true);}};$("saved-definitions").append(button);}}
async function exportDefinition(format){try{const definition=readDefinition();const response=await api(`/api/definitions/export/${format}`,definition);const blob=await response.blob();const url=URL.createObjectURL(blob);const link=document.createElement("a");link.href=url;link.download=`${definition.id}.${format}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);$("definition-status").textContent="Validated definition · "+response.headers.get("X-Definition-Hash");notify(`${format.toUpperCase()} definition downloaded. You can load the exported file back into this builder.`);}catch(error){notify(error.message,true);}}

$("definition-form").addEventListener("submit",async event=>{event.preventDefault();try{const result=await(await api("/api/definitions/validate",readDefinition())).json();$("definition-status").textContent="Valid definition · "+result.hash;notify("Definition validated against the shared runtime schema.");}catch(error){notify(error.message,true);}});
$("definition-form").addEventListener("input",invalidatePreview);
$("model").addEventListener("change",updateModelDetail);
$("add-skill").onclick=()=>{addSkill();invalidatePreview();};
$("reset-template").onclick=()=>{fillDefinition(catalog.default_definition);notify("Example tutor loaded. Change its ID to create a separate definition.");};
$("save-definition").onclick=async()=>{try{const result=await(await api("/api/definitions",readDefinition())).json();$("definition-status").textContent=`Saved ${result.id} version ${result.version} · ${result.hash}`;notify("Version saved locally. Change the version number before saving different settings.");await refreshSaved();}catch(error){notify(error.message,true);}};
$("export-yaml").onclick=()=>exportDefinition("yaml");$("export-json").onclick=()=>exportDefinition("json");
$("import-file").addEventListener("change",async event=>{const file=event.target.files[0];if(!file)return;try{if(file.size>200000)throw Error("Choose a definition smaller than 200 KB.");const data=await(await api("/api/definitions/import",{text:await file.text(),format:file.name.toLowerCase().endsWith(".json")?"json":"yaml"})).json();fillDefinition(data.definition);$("definition-status").textContent="Loaded export · "+data.hash;notify("Exported definition loaded and validated. It is ready to test.");}catch(error){notify(error.message,true);}finally{event.target.value="";}});
$("scenario").addEventListener("change",()=>{try{if(previewBusy)throw Error("Finish or cancel the current test first.");const scenario=catalog.scenarios.find(scenario=>scenario.id===$("scenario").value);if(!scenario)return;const context=scenario.context;$("assignment").value=context.assignment;$("requested-support").value=context.requested_support||"";$("artifact").value=context.current_artifact?JSON.stringify(context.current_artifact,null,2):"";const evidence=context.learning_evidence[0];$("concept").value=evidence?.concept||"";$("observation").value=evidence?.observation||"";$("evidence-source").value=evidence?.source||"student_report";$("student-message").value=scenario.messages[0].replace(/\s*\/no_think\s*$/,"");freshConversation();}catch(error){notify(error.message,true);}});
$("follow-up-example").onclick=()=>{$("student-message").value="I am still confused. Please explain using a library example, then let me try the assignment myself.";$("student-message").focus();};
$("new-test").onclick=()=>{try{freshConversation();notify("A new test will use the current tutor settings and learning context.");}catch(error){notify(error.message,true);}};
$("message-form").addEventListener("submit",async event=>{event.preventDefault();try{const definition=readDefinition(),context=readContext(),message=$("student-message").value.trim();if(!message)throw Error("Enter a student message.");const model=catalog.models.find(model=>model.id===definition.model);if(!model?.preview_supported)throw Error("Choose a configured real model to test tutoring.");setBusy(true);setState("Generating…");notify("Generating and reviewing a tutor response. Specialist review adds model calls; local CPU generation can take several minutes.");let data;if(previewId){data=await(await api(`/api/previews/${previewId}/turns`,{message,context})).json();}else{data=await(await api("/api/previews",{definition,context,message,learner_id:$("learner-id").value.trim()||null})).json();previewId=data.id;renderedSignature="";$("tested-definition").textContent=JSON.stringify(definition,null,2);}$("student-message").value="";await pollPreview();}catch(error){setBusy(false);setState("Failed");notify(error.message,true);}});
$("cancel-test").onclick=async()=>{try{if(!previewId)return;clearTimeout(pollTimer);await api(`/api/previews/${previewId}/cancel`,{});await pollPreview();}catch(error){notify(error.message,true);}};

function addSubagent(sub={name:"specialist",role:"advisor",model:"local",instructions:"Suggest one suitable intervention based on supplied evidence.",tools:[],max_model_calls:1}){
 const row=document.createElement("div");row.className="subagent-row";
 function field(label,cls,value,tag="input"){const wrap=document.createElement("label");wrap.textContent=label;const input=document.createElement(tag);input.className=cls;input.value=value;wrap.append(input);row.append(wrap);return input;}
 field("Specialist name","sub-name",sub.name);const role=field("Role","sub-role","","select");for(const value of ["advisor","reviewer"]){const o=document.createElement("option");o.value=value;o.textContent=value==="reviewer"?"Automatic teaching reviewer":"Advisor available to the tutor";role.append(o);}role.value=sub.role;
 const model=field("Registered model","sub-model","","select");for(const item of catalog.models){const o=document.createElement("option");o.value=item.id;o.textContent=item.id;model.append(o);}model.value=sub.model;
 field("Specialist instructions","sub-instructions",sub.instructions,"textarea");field("Read-only tool names (reviewer must be empty)","sub-tools",(sub.tools||[]).join(", "));
 const calls=field("Maximum model calls","sub-calls",sub.max_model_calls||1);calls.type="number";calls.min=1;calls.max=4;
 const remove=document.createElement("button");remove.type="button";remove.className="quiet";remove.textContent="Remove specialist";remove.onclick=()=>{row.remove();invalidatePreview();};row.append(remove);$("subagents").append(row);
}
function renderApprovals(items){
 $("approval-panel").hidden=false;$("approvals").replaceChildren();
 for(const item of items){const box=document.createElement("div");const payload=item.value;const info=document.createElement("pre");info.textContent=JSON.stringify(payload,null,2);box.append(info);
 let editor;if(payload.kind==="tutor_reply"){const label=document.createElement("label");label.textContent="Educator-edited reply (optional)";editor=document.createElement("textarea");editor.value=payload.draft.tutor_reply;label.append(editor);box.append(label);}
 for(const type of payload.kind==="tutor_reply"?["approve","edit","reject"]:["approve","reject"]){const button=document.createElement("button");button.type="button";button.className="secondary";button.textContent=type==="edit"?"Release edited reply":type==="approve"?"Approve":"Reject";
 button.onclick=async()=>{try{const decision=payload.kind==="tutor_reply"?{type,...(type==="edit"?{text:editor.value}:{})}:{decisions:(payload.action_requests||[]).map(()=>({type}))};setBusy(true);$("approval-panel").hidden=true;await api(`/api/previews/${previewId}/approvals`,{interrupt_id:item.id,decision});await pollPreview();}catch(e){setBusy(false);notify(e.message,true);}};box.append(button);}
 $("approvals").append(box);}
}
function learnerPath(){const id=$("learner-id").value.trim();if(!id)throw Error("Enter a fictional learner ID.");return `/api/learners/${encodeURIComponent(id)}`;}
function namespaceQuery(){return `?namespace=${encodeURIComponent($("memory-namespace").value.trim()||"modeling")}`;}
async function refreshNotes(){const notes=await(await api(learnerPath()+"/notes"+namespaceQuery())).json();$("learner-notes").replaceChildren();if(!notes.length)$("learner-notes").textContent="No approved notes for this learner and subject.";for(const note of notes){const div=document.createElement("div");div.className="note";const p=document.createElement("p");p.textContent=`${note.concept}: ${note.observation} (${note.source}; saved ${new Date(note.created*1000).toLocaleString()}; expires ${new Date(note.expires*1000).toLocaleDateString()})`;const del=document.createElement("button");del.type="button";del.className="quiet";del.textContent="Delete note";del.onclick=async()=>{try{await api(learnerPath()+`/notes/${note.id}`+namespaceQuery(),undefined,"DELETE");await refreshNotes();}catch(e){notify(e.message,true);}};div.append(p,del);$("learner-notes").append(div);}}
$("add-subagent").onclick=()=>{addSubagent();invalidatePreview();};
$("load-governed").onclick=()=>{fillDefinition(catalog.governed_definition);notify("Governed tutor loaded. Replies require educator approval; approved notes are reused for the same learner ID.");};
$("learner-id").addEventListener("input",()=>{if(!previewBusy){previewId=null;$("learner-notes").replaceChildren();$("learner-audit").textContent="";$("approval-panel").hidden=true;}});
$("refresh-notes").onclick=()=>refreshNotes().catch(e=>notify(e.message,true));
$("refresh-audit").onclick=async()=>{try{$("learner-audit").textContent=JSON.stringify(await(await api(learnerPath()+"/audit"+namespaceQuery())).json(),null,2);}catch(e){notify(e.message,true);}};
$("approve-note").onclick=async()=>{try{await api("/api/learner-notes",{learner_id:$("learner-id").value.trim(),namespace:$("memory-namespace").value.trim(),concept:$("note-concept").value.trim(),observation:$("note-observation").value.trim(),source:$("note-source").value,retention_days:Number($("memory-days").value),approved:true});await refreshNotes();notify("Educator-approved note saved. It will be recalled on the next turn or a fresh session with this learner ID.");}catch(e){notify(e.message,true);}};
async function init(){try{catalog=await(await api("/api/catalog")).json();for(const [value,label] of Object.entries(actionLabels))checkbox("actions",value,label);for(const tool of catalog.tools)checkbox("tools",tool.name,tool.name,tool.description);for(const model of catalog.models){const option=document.createElement("option");option.value=model.id;option.textContent=`${model.id}${model.actual_model?" — "+model.actual_model:" — not configured"}`;$("model").append(option);}for(const scenario of catalog.scenarios){const option=document.createElement("option");option.value=scenario.id;option.textContent=scenario.title;$("scenario").append(option);}fillDefinition(catalog.default_definition);$("scenario").value="beginner";$("scenario").dispatchEvent(new Event("change"));await refreshSaved();notify("Ready. Configure the tutor, download a definition, or try a fictional student situation.");}catch(error){notify(error.message,true);$("send-message").disabled=true;}}
init();

// Reveal invalid controls inside collapsed advanced settings.
$("definition-form").addEventListener("invalid", event => {
  let node = event.target.parentElement;
  while (node && node !== $("definition-form")) {
    if (node.tagName === "DETAILS") node.open = true;
    node = node.parentElement;
  }
}, true);

// Shared scrollbar for both panels; individual scrolling stays independent.
(() => {
  const layout = document.querySelector('.layout');
  const panels = [...layout.querySelectorAll(':scope > .card')];
  if (panels.length !== 2 ||
      document.getElementById('shared-scroll-control')) return;

  const wrapper = document.createElement('div');
  wrapper.id = 'shared-scroll-control';
  wrapper.className = 'shared-scroll-control';
  wrapper.title = 'Scroll both panels together';

  const label = document.createElement('span');
  label.className = 'shared-scroll-label';
  label.textContent = 'Both';

  const rail = document.createElement('div');
  rail.className = 'shared-scroll-rail';
  rail.tabIndex = 0;
  rail.setAttribute('role', 'region');
  rail.setAttribute('aria-label', 'Scroll both panels together');

  const spacer = document.createElement('div');
  spacer.className = 'shared-scroll-spacer';
  rail.append(spacer);
  wrapper.append(label, rail);
  layout.append(wrapper);

  let scheduled = false;
  function refresh() {
    scheduled = false;
    if (!wrapper.clientHeight) return;
    const range = Math.max(
      1, ...panels.map(p => p.scrollHeight - p.clientHeight)
    );
    const height = `${rail.clientHeight + range}px`;
    if (spacer.style.height !== height) spacer.style.height = height;
  }

  function schedule() {
    if (!scheduled) {
      scheduled = true;
      requestAnimationFrame(refresh);
    }
  }

  rail.addEventListener('scroll', () => {
    const range = rail.scrollHeight - rail.clientHeight;
    if (range <= 0) return;
    const fraction = rail.scrollTop / range;
    panels.forEach(panel => {
      panel.scrollTop =
        fraction * (panel.scrollHeight - panel.clientHeight);
    });
  }, {passive: true});

  const observer = new ResizeObserver(schedule);
  panels.forEach(panel => {
    observer.observe(panel);
    [...panel.children].forEach(child => observer.observe(child));
    panel.addEventListener('toggle', schedule, true);
    new MutationObserver(schedule).observe(panel, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: ['open', 'hidden']
    });
  });

  window.addEventListener('resize', schedule);
  schedule();
})();
