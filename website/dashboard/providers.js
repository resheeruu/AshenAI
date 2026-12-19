(() => {
 "use strict";
 const api=window.location.origin,form=document.getElementById("provider-form"),status=document.getElementById("form-status"),list=document.getElementById("keys"),listStatus=document.getElementById("keys-status"),save=document.getElementById("save");
 const provider=document.getElementById("provider"),oauthPanel=document.getElementById("openrouter-oauth"),oauthButton=document.getElementById("openrouter-auth"),oauthStatus=document.getElementById("oauth-status"),aiMode=document.getElementById("ai-mode"),aiModeStatus=document.getElementById("ai-mode-status");
 const backupKeysEnabled=document.getElementById("backup-keys-enabled"),backupKeysStatus=document.getElementById("backup-keys-status");
 let csrf="",oauthState="not_connected",savedKeys=[],credentialHealth=new Map();
 const catalogSearch=document.getElementById("provider-catalog-search"),catalogList=document.getElementById("provider-catalog-list"),catalogStatus=document.getElementById("provider-catalog-status"),catalogResults=document.getElementById("provider-catalog-results"),resetCatalogFilters=document.getElementById("reset-provider-catalog-filters");
 let catalogProviders=[],pickerCatalog={},currentBillingMode="free",modelPreferences={favorites:[],recent:[]},compareModels=[];
 const recommendationTask=document.getElementById("recommendation-task"),recommendationContext=document.getElementById("recommendation-context"),recommendationResults=document.getElementById("model-recommendation-results");
 const billingFilter=document.getElementById("catalog-billing-filter"),modalityFilter=document.getElementById("catalog-modality-filter"),contextFilter=document.getElementById("catalog-context-filter"),scopeFilter=document.getElementById("catalog-scope-filter"),selectionStatus=document.getElementById("catalog-selection-status"),comparisonItems=document.getElementById("model-comparison-items");
 const serviceCatalogList=document.getElementById("service-provider-discovery-list");
 const serviceCatalogStatus=document.getElementById("service-provider-discovery-status");
 const serviceCatalogSearch=document.getElementById("service-provider-search");
 let currentServiceCatalog={};
 function renderServiceProviderCatalog(services){
  if(!serviceCatalogList)return;
  if(services)currentServiceCatalog=services;
  services=currentServiceCatalog;
  const query=(serviceCatalogSearch?.value||"").trim().toLowerCase();
  serviceCatalogList.replaceChildren();
  if(serviceCatalogStatus)serviceCatalogStatus.textContent="Separate service catalogs loaded. Discovery candidates are informational and cannot be connected until a native adapter is implemented and tested.";
  const labels={chat:"AI Chat",image:"Imagine · Image Generation",voice:"Great Sage Voice"};
  for(const service of ["chat","image","voice"]){
   const data=services?.[service]||{},providers=Array.isArray(data.providers)?data.providers:[];
   const visibleProviders=providers.filter(item=>!query||[
    item.id,item.name,item.description,...(item.models||[]).map(model=>model.id)
   ].join(" ").toLowerCase().includes(query));
   const section=document.createElement("section");section.className="provider-catalog-service";
   const heading=document.createElement("h3");heading.textContent=labels[service];section.append(heading);
   if(service==="chat"){
    const note=document.createElement("p");note.className="form-hint";note.textContent="The detailed chat provider and model catalog is shown below, including model fit, context, modality and Free allow-list information.";
    const link=document.createElement("a");link.href="#chat-provider-model-catalog";link.textContent="Browse chat providers and models";
    section.append(note,link);serviceCatalogList.append(section);continue;
   }
   const summary=document.createElement("p");summary.className="form-hint";
   summary.textContent=service==="chat"
    ?(data.providerCount||0)+" discovered providers · "+(data.modelCount||0)+" models · snapshot "+(data.status||"unknown")
    :(data.connectableCount||0)+" connectable · "+(data.candidateCount||0)+" research candidates";
   section.append(summary);
   if(!visibleProviders.length){const empty=document.createElement("p");empty.className="form-hint";empty.textContent=query?"No matching providers or models in this service.":"No provider records are available for this service.";section.append(empty);}
   for(const item of visibleProviders){
    const row=document.createElement("article");row.className="provider-catalog-row";
    const head=document.createElement("div");head.className="provider-catalog-head";
    const name=document.createElement("strong");name.textContent=String(item.name||item.id||"Unnamed provider");
    const state=document.createElement("span");state.className="provider-catalog-state";
    state.textContent=item.connectionStatus==="connectable"?"Native adapter · connectable":"Discovery only · adapter needed";
    head.append(name,state);row.append(head);
    if(item.description){const description=document.createElement("p");description.className="form-hint";description.textContent=item.description;row.append(description);}
    const detail=document.createElement("p");detail.className="form-hint";
    detail.textContent=(item.modelCount||0)+" listed models · billing "+String(item.billingClassification||"unverified").replaceAll("_"," ");
    if(service==="voice")detail.textContent+=" · Great Sage voice identity remains locked";
    row.append(detail);
    const modelIds=(item.models||[]).map(model=>model.id).filter(Boolean).slice(0,4);
    if(modelIds.length){const modelList=document.createElement("p");modelList.className="form-hint";modelList.textContent="Models: "+modelIds.join(" · ")+(item.modelCount>modelIds.length?" · and more":"");row.append(modelList);}
    const url=item.documentationUrl||item.website;
    if(typeof url==="string"&&url.startsWith("https://")){
     const link=document.createElement("a");link.href=url;link.target="_blank";link.rel="noopener noreferrer";link.textContent="Official documentation";row.append(link);
    }
    const pricingUrl=item.billingEvidenceUrl;
    if(typeof pricingUrl==="string"&&pricingUrl.startsWith("https://fal.ai/")){
     const pricingLink=document.createElement("a");pricingLink.href=pricingUrl;pricingLink.target="_blank";pricingLink.rel="noopener noreferrer";pricingLink.textContent="Current model pricing";row.append(pricingLink);
    }
    section.append(row);
   }
   serviceCatalogList.append(section);
  }
  if(services?.policy?.automaticFreeEnrollment===false){
   const note=document.createElement("p");note.className="form-hint";note.textContent="Safety policy: discovery never grants Free eligibility or automatically enables routing.";
   serviceCatalogList.append(note);
  }
 }
 const catalogChanges=document.createElement("div");
 catalogChanges.id="provider-catalog-change-details";
 catalogChanges.className="form-hint";
 if(catalogStatus)catalogStatus.insertAdjacentElement("afterend",catalogChanges);
 function renderCatalogChanges(changes,providers){
  if(!catalogChanges)return;
  catalogChanges.replaceChildren();
  if(!changes?.baseline_available){
   catalogChanges.textContent="A first comparison baseline is being established. The next refresh will show exact additions and removals.";
   return;
  }
  const groups=[
   ["New providers",changes.added_providers||[],id=>providers[id]?.name||id],
   ["Removed providers",changes.removed_providers||[],id=>id],
   ["New models",changes.added_models||[],item=>(providers[item.provider]?.name||item.provider)+" · "+item.id],
   ["Removed models",changes.removed_models||[],item=>(providers[item.provider]?.name||item.provider)+" · "+item.id],
   ["Updated providers",changes.changed_providers||[],id=>providers[id]?.name||id]
  ];
  let changed=false;
  for(const [label,items,format] of groups){
   if(!items.length)continue;
   changed=true;
   const line=document.createElement("p");
   line.textContent=label+": "+items.slice(0,8).map(format).join(", ")+(items.length>8?" · +"+(items.length-8)+" more":"");
   catalogChanges.append(line);
  }
  if(!changed)catalogChanges.textContent="No provider or model changes detected in the latest refresh.";
 }
 function modelKey(item){return item.provider+"::"+item.model;}
 function hasPreference(kind,providerId,modelId){return (modelPreferences[kind]||[]).some(item=>item.provider===providerId&&item.model===modelId);}
 async function persistModelPreferences(){
  if(!csrf)throw new Error("Sign in with Discord to save model preferences.");
  modelPreferences=await request("/api/v1/dashboard/model-preferences",{method:"PUT",headers:{"X-CSRF-Token":csrf},body:JSON.stringify(modelPreferences)});
 }
 async function toggleFavorite(providerId,modelId,button){
  const item={provider:providerId,model:modelId},key=modelKey(item);
  const next=(modelPreferences.favorites||[]).filter(entry=>modelKey(entry)!==key);
  if(next.length===(modelPreferences.favorites||[]).length)next.unshift(item);
  modelPreferences.favorites=next.slice(0,20);
  try{await persistModelPreferences();renderProviderCatalog();selectionStatus.textContent=hasPreference("favorites",providerId,modelId)?"Added to favorites.":"Removed from favorites.";}
  catch(error){selectionStatus.textContent="Could not save favorite: "+error.message;}
 }
 function recordRecent(providerId,modelId){
  const item={provider:providerId,model:modelId};
  modelPreferences.recent=[item,...(modelPreferences.recent||[]).filter(entry=>modelKey(entry)!==modelKey(item))].slice(0,10);
  persistModelPreferences().then(()=>renderProviderCatalog()).catch(error=>{selectionStatus.textContent="Model selected, but recent history could not be saved: "+error.message;});
 }
 function renderComparison(){
  if(!comparisonItems)return;
  comparisonItems.replaceChildren();
  if(!compareModels.length){const note=document.createElement("p");note.className="form-hint";note.textContent="Choose up to three models below. Comparison is informational; it does not change billing or routing.";comparisonItems.append(note);return;}
  for(const item of compareModels){
   const card=document.createElement("div");card.className="model-comparison-item";
   const title=document.createElement("strong");title.textContent=item.model;card.append(title);
   const meta=document.createElement("p");meta.className="form-hint";meta.textContent=item.provider+" · "+(item.freeEligible?"Free allow-listed":"Not Free allow-listed")+" · Context "+(item.context||"not reported")+" · Output "+(item.max_output||"not reported")+" · "+(item.modality||"modality not reported");card.append(meta);
   const remove=document.createElement("button");remove.type="button";remove.className="btn btn-secondary btn-sm";remove.textContent="Remove";remove.addEventListener("click",()=>{compareModels=compareModels.filter(value=>modelKey(value)!==modelKey(item));renderComparison();renderProviderCatalog();});card.append(remove);
   comparisonItems.append(card);
  }
 }
 function toggleCompare(providerId,model,providerName){
  const item={provider:providerId,model:model.id,providerName,freeEligible:!!pickerCatalog[providerId]?.find(entry=>entry.id===model.id)?.freeEligible,context:model.context||"",max_output:model.max_output||"",modality:model.modality||""};
  const key=modelKey(item);
  if(compareModels.some(value=>modelKey(value)===key))compareModels=compareModels.filter(value=>modelKey(value)!==key);
  else if(compareModels.length>=3){selectionStatus.textContent="Compare up to three models at a time. Remove one to add another.";return;}
  else compareModels.push(item);
  renderComparison();renderProviderCatalog();
 }
 function contextNumber(value){
  const match=String(value||"").trim().toUpperCase().match(/^([0-9]+(?:[.][0-9]+)?)([KMB])?$/);
  if(!match)return 0;
  const scale={K:1024,M:1048576,B:1073741824}[(match[2]||"").toUpperCase()]||1;
  return Number(match[1])*scale;
 }
 function selectCatalogModel(providerId,model,button){
  const supported=Array.isArray(pickerCatalog[providerId]);
  if(!supported){selectionStatus.textContent="This provider is discovery-only in AshenAI and cannot be selected yet.";return;}
  const entry=pickerCatalog[providerId].find(item=>item.id===model.id);
  if(!entry){selectionStatus.textContent="This model is not in the authenticated model catalog. Refresh and try again.";return;}
  const apply=()=>{
   provider.value=providerId;
   document.getElementById("model").value=model.id;
   discoveredModels.hidden=true;
   updateProviderMode();
   recordRecent(providerId,model.id);
   selectionStatus.textContent=(entry.freeEligible?"Free allow-listed model selected: ":"Model selected in Paid mode: ")+model.id+" · "+providerId+". Save and test the connection above.";
   catalogList.querySelectorAll(".provider-catalog-model-card").forEach(card=>card.classList.remove("is-selected"));
   button.closest(".provider-catalog-model-card")?.classList.add("is-selected");
   document.getElementById("provider").scrollIntoView({behavior:"smooth",block:"center"});
  };
  if(!entry.freeEligible&&currentBillingMode!=="paid"){
   selectionStatus.replaceChildren();
   const warning=document.createElement("span");
   warning.textContent="This model is not on AshenAI's verified Free allow-list. Switching to Paid mode may incur provider charges. ";
   const confirm=document.createElement("button");
   confirm.type="button";confirm.className="btn btn-danger btn-sm";confirm.textContent="Confirm Paid mode and select";
   confirm.addEventListener("click",async()=>{
    confirm.disabled=true;
    try{
     const result=await request("/api/v1/dashboard/ai-mode",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({mode:"paid"})});
     currentBillingMode=result.mode||"paid";aiMode.value=currentBillingMode;aiModeStatus.textContent=result.description||"Paid mode enabled.";renderModelRecommendations();
     apply();
    }catch(error){selectionStatus.textContent="Could not enable Paid mode: "+error.message;confirm.disabled=false;}
   });
   selectionStatus.append(warning,confirm);
   return;
  }
  apply();
 }
 function renderModelRecommendations(){
  if(!recommendationResults)return;
  recommendationResults.replaceChildren();
  const task=recommendationTask?.value||"general",minimum=Number(recommendationContext?.value||0);
  const candidates=[];
  for(const item of catalogProviders){
   const providerId=item.adapter_id||item.id;
   if(!Array.isArray(pickerCatalog[providerId]))continue;
   const models=(item.models||[]).map(model=>({...model}));
   for(const entry of (pickerCatalog[providerId]||[])){if(!models.some(model=>model.id===entry.id))models.push({id:entry.id});}
   for(const model of models){
    const id=String(model.id||"");
    const entry=pickerCatalog[providerId].find(value=>value.id===id);
    if(!entry)continue;
    const context=contextNumber(model.context);
    const modality=String(model.modality||"").toLowerCase();
    if(minimum&&(!context||context<minimum))continue;
    let match=false,reason="";
    if(task==="vision"){
     match=/(vision|image|multimodal)/.test(modality)||/(vision|vl|multimodal)/i.test(id);
     reason=modality?"Catalog modality: "+model.modality:"Model ID contains a vision-related marker; verify provider support.";
    }else if(task==="coding"){
     match=/(code|coder|codestral)/i.test(id);
     reason="Model ID contains a coding-related marker; no coding benchmark is available.";
    }else if(task==="reasoning"){
     match=/(reason|reasoner|r1|o[134])/i.test(id);
     reason="Model ID contains a reasoning-related marker; no reasoning benchmark is available.";
    }else if(task==="long-context"){
     match=!!context;
     reason="Reported context: "+(model.context||"not reported")+".";
    }else{
     match=true;
     reason="General-purpose catalog entry; no quality or latency score is available.";
    }
    if(!match)continue;
    if(currentBillingMode==="free"&&!entry.freeEligible)continue;
    const score=(entry.freeEligible?1000:0)+(context?Math.min(context/1024,512):0);
    candidates.push({providerId,providerName:item.name||providerId,model,entry,reason,score});
   }
  }
  candidates.sort((a,b)=>b.score-a.score);
  const chosen=candidates.slice(0,6);
  if(!chosen.length){
   const empty=document.createElement("p");empty.className="form-hint";
   empty.textContent=currentBillingMode==="free"?"No native model matches these catalog requirements on the Free allow-list. Try another task or reduce the context requirement. Paid models are intentionally excluded while Free mode is active.":"No native model has enough catalog information to match these requirements. Try another task or reduce the context requirement.";
   recommendationResults.append(empty);return;
  }
  for(const item of chosen){
   const card=document.createElement("article");card.className="model-recommendation-card";
   const name=document.createElement("strong");name.textContent=item.model.id;card.append(name);
   const meta=document.createElement("p");meta.className="form-hint";meta.textContent=item.providerName+" · "+(item.entry.freeEligible?"AshenAI Free allow-listed":"Not Free allow-listed");card.append(meta);
   const capability=document.createElement("p");capability.className="form-hint";capability.textContent=item.reason+(item.model.context?" · Context "+item.model.context:" · Context unknown")+(item.model.max_output?" · Max output "+item.model.max_output:"");card.append(capability);
   const action=document.createElement("button");action.type="button";action.className="btn btn-secondary btn-sm";action.textContent="Select model";action.addEventListener("click",()=>{
    selectCatalogModel(item.providerId,item.model,{closest:()=>null});
   });card.append(action);
   recommendationResults.append(card);
  }
 }
 function renderProviderCatalog(){
  if(!catalogList)return;
  const q=(catalogSearch?.value||"").trim().toLowerCase();
  const billing=billingFilter?.value||"all",modality=modalityFilter?.value||"all",minimum=Number(contextFilter?.value||0),scope=scopeFilter?.value||"all";
  catalogList.replaceChildren();
  let shown=0,visibleProviders=0,totalMatches=0;
  for(const item of catalogProviders){
   const providerId=item.adapter_id||item.id;
   const providerSupported=Array.isArray(pickerCatalog[providerId]);
   const models=(item.models||[]).map(model=>({...model}));
   for(const entry of (pickerCatalog[providerId]||[])){if(!models.some(model=>model.id===entry.id))models.push({id:entry.id,billing_classification:"unverified",routable:true});}
   const visibleModels=models.filter(model=>{
    const id=String(model.id||"");
    const free=!!pickerCatalog[providerId]?.find(entry=>entry.id===id)?.freeEligible;
    const searchText=[item.name,item.description,id,model.context,model.max_output,model.modality,model.rate_limit,model.billing_classification].join(" ").toLowerCase();
    if(q&&!searchText.includes(q))return false;
    if(scope==="favorites"&&!hasPreference("favorites",providerId,id))return false;
    if(scope==="recent"&&!hasPreference("recent",providerId,id))return false;
    if(billing==="free"&&!free)return false;
    if(billing==="not-free"&&free)return false;
    const modalityText=String(model.modality||"").toLowerCase();
    if(modality==="text"&&!modalityText.includes("text"))return false;
    if(modality==="multimodal"&&!/(vision|image|audio|video|multimodal)/.test(modalityText))return false;
    if(minimum&&contextNumber(model.context)<minimum)return false;
    return true;
   });
   if(q&&!visibleModels.length&&!([item.name,item.description].join(" ").toLowerCase().includes(q)))continue;
   if((billing!=="all"||modality!=="all"||minimum||scope!=="all")&&!visibleModels.length)continue;
   visibleProviders++;totalMatches+=visibleModels.length;
   const row=document.createElement("article");row.className="provider-catalog-row";
   const head=document.createElement("div");head.className="provider-catalog-head";
   const identity=document.createElement("div");identity.className="provider-key-identity";
   const icon=window.AshenProviderIcons?.createImage(providerId,28);if(icon)identity.append(icon);
   const title=document.createElement("strong");title.textContent=item.name;identity.append(title);
   const state=document.createElement("span");state.className="provider-catalog-state";state.textContent=providerSupported?"Native adapter · selectable":"Discovery only";
   head.append(identity,state);row.append(head);
   const verification=item.verification||{},billingClass=verification.billing_classification||"unverified";
   const integration=verification.integration_status||(item.adapter_status==="native"?"adapter_available_billing_unverified":"not_integrated");
   const meta=document.createElement("p");meta.className="form-hint";meta.textContent=(item.category||"Provider")+" · "+(item.model_count||0)+" discovered models · Integration: "+integration.replaceAll("_"," ")+" · Provider billing review: "+billingClass.replaceAll("_"," ");row.append(meta);
   if(item.description){const desc=document.createElement("p");desc.className="form-hint";desc.textContent=item.description;row.append(desc);}
   const modelList=document.createElement("div");modelList.className="provider-catalog-model-list";
   for(const model of visibleModels.slice(0,30)){
    shown++;
    const card=document.createElement("div");card.className="provider-catalog-model-card";
    const name=document.createElement("strong");name.className="provider-catalog-model";name.textContent=model.id||"Unnamed model";card.append(name);
    const details=[];if(model.context)details.push("Context "+model.context);if(model.max_output)details.push("Max output "+model.max_output);if(model.modality)details.push("Modalities "+model.modality);if(model.rate_limit)details.push("Reported limits "+model.rate_limit);
    if(details.length){const detail=document.createElement("p");detail.className="form-hint";detail.textContent=details.join(" · ");card.append(detail);}
    const eligible=!!pickerCatalog[providerId]?.find(entry=>entry.id===model.id)?.freeEligible;
    const trust=document.createElement("p");trust.className="form-hint";trust.textContent=(eligible?"AshenAI Free allow-list":"Not on AshenAI Free allow-list")+" · Catalog billing: "+String(model.billing_classification||billingClass||"unverified").replaceAll("_"," ")+" · "+(model.routable===false?"Discovery record only":"Availability and billing still depend on provider account");card.append(trust);
    const actions=document.createElement("div");actions.className="model-card-actions";
    const favorite=document.createElement("button");favorite.type="button";favorite.className="btn btn-secondary btn-sm";favorite.textContent=hasPreference("favorites",providerId,model.id)?"★ Favorited":"☆ Favorite";favorite.setAttribute("aria-pressed",String(hasPreference("favorites",providerId,model.id)));favorite.addEventListener("click",()=>toggleFavorite(providerId,model.id,favorite));actions.append(favorite);
    const compare=document.createElement("button");compare.type="button";compare.className="btn btn-secondary btn-sm";compare.textContent=compareModels.some(entry=>modelKey(entry)===modelKey({provider:providerId,model:model.id}))?"Remove compare":"Compare";compare.setAttribute("aria-pressed",String(compareModels.some(entry=>modelKey(entry)===modelKey({provider:providerId,model:model.id}))));compare.addEventListener("click",()=>toggleCompare(providerId,model,item.name));actions.append(compare);
    const choose=document.createElement("button");choose.type="button";choose.className="btn btn-secondary btn-sm";choose.textContent=providerSupported?"Use this model":"Not selectable";choose.disabled=!providerSupported;choose.addEventListener("click",()=>selectCatalogModel(providerId,model,choose));actions.append(choose);card.append(actions);
    modelList.append(card);
   }
   if(visibleModels.length)row.append(modelList);
   if(!visibleModels.length&&(!q||[item.name,item.description].join(" ").toLowerCase().includes(q))){const note=document.createElement("p");note.className="form-hint";note.textContent="No model entries match the selected filters.";row.append(note);}
   const links=document.createElement("div");links.className="form-hint";
   if(item.website){const a=document.createElement("a");a.href=item.website;a.target="_blank";a.rel="noopener noreferrer";a.textContent="Provider website";links.append(a);}
   if(item.base_url&&item.website)links.append(document.createTextNode(" · "));
   if(item.base_url){const base=document.createElement("span");base.textContent="API: "+item.base_url;links.append(base);}
   if(links.childNodes.length)row.append(links);
   catalogList.append(row);
  }
  if(!catalogList.childNodes.length){const empty=document.createElement("p");empty.className="form-hint";empty.textContent="No matching providers or models. Clear a filter or try a broader search.";catalogList.append(empty);}
  if(catalogResults)catalogResults.textContent=visibleProviders+" provider"+(visibleProviders===1?"":"s")+" · "+totalMatches.toLocaleString()+" matching model"+(totalMatches===1?"":"s")+(totalMatches>shown?" · showing up to 30 per provider":"");
  if(selectionStatus&&!selectionStatus.textContent)selectionStatus.textContent=totalMatches+" model entries match the current filters.";
 }
 const chatCatalogSearch=document.getElementById("provider-catalog-search");
 serviceCatalogSearch?.addEventListener("input",()=>{
  if(chatCatalogSearch&&chatCatalogSearch.value!==serviceCatalogSearch.value){
   chatCatalogSearch.value=serviceCatalogSearch.value;
   chatCatalogSearch.dispatchEvent(new Event("input",{bubbles:true}));
  }
  renderServiceProviderCatalog(currentServiceCatalog);
 });
 chatCatalogSearch?.addEventListener("input",()=>{
  if(serviceCatalogSearch&&serviceCatalogSearch.value!==chatCatalogSearch.value){
   serviceCatalogSearch.value=chatCatalogSearch.value;
   renderServiceProviderCatalog(currentServiceCatalog);
  }
 });
 async function loadProviderCatalog(){
  if(!catalogList)return;
  try{
   // The discovery snapshot is public metadata. Personalized selectable models,
   // favorites and recent selections remain behind the Discord OAuth session.
   const data=await request("/api/v1/provider-catalog");
   catalogProviders=Object.values(data.providers||{});
   renderServiceProviderCatalog(data.services||{});
   const summary=data.summary||{},modelSourceDate=data.sources?.mnfst_catalog?.updated_at||"not reported",healthSourceDate=data.sources?.open_free_status?.updated_at||"not reported";
   const changes=data.changes||{},delta=changes.summary||{};
   const changeText=changes.baseline_available?" · changes since previous sync: +"+(delta.added_providers||0)+" / -"+(delta.removed_providers||0)+" providers, +"+(delta.added_models||0)+" / -"+(delta.removed_models||0)+" models, "+(delta.changed_providers||0)+" provider updates":" · initial comparison baseline";
   catalogStatus.textContent=data.generated_at?"Last synced "+new Date(data.generated_at).toLocaleString()+" · "+(summary.provider_count||0)+" providers · "+(summary.model_count||0)+" models"+changeText+" · model source updated "+modelSourceDate+" · health source updated "+healthSourceDate+". Sync runs every six hours; upstream source dates are shown separately.":"The automatic catalog refresh has not completed yet.";
   renderCatalogChanges(data.changes,data.providers||{});
   try{
    const [picker,preferences]=await Promise.all([
     request("/api/v1/dashboard/models"),
     request("/api/v1/dashboard/model-preferences")
    ]);
    pickerCatalog=picker.providers||{};
    currentBillingMode=picker.billingMode||"free";
    modelPreferences=preferences||{favorites:[],recent:[]};
   }catch(error){
    if(error.status!==401)throw error;
    pickerCatalog={};
    modelPreferences={favorites:[],recent:[]};
    catalogStatus.textContent+=" Sign in with Discord to see your personalized selectable models, favorites and recent models.";
   }
   renderComparison();
   renderProviderCatalog();
   renderModelRecommendations();
  }catch(e){
   catalogStatus.textContent=e.status===401
    ?"Sign in with Discord to view your personalized provider catalog."
    :"Provider/model discovery is temporarily unavailable: "+e.message;
  }
 }
 resetCatalogFilters?.addEventListener("click",()=>{if(catalogSearch)catalogSearch.value="";[billingFilter,modalityFilter,contextFilter,scopeFilter].forEach(control=>{if(control)control.value=control===contextFilter?"0":"all";});renderProviderCatalog();if(catalogResults)catalogResults.textContent="Filters cleared · showing the full provider catalog.";catalogSearch?.focus();});
 catalogSearch?.addEventListener("input",renderProviderCatalog);
 [billingFilter,modalityFilter,contextFilter,scopeFilter].forEach(control=>control?.addEventListener("change",renderProviderCatalog));
 [recommendationTask,recommendationContext].forEach(control=>control?.addEventListener("change",renderModelRecommendations));
 const connectIntentKey="ashenai:connect-openrouter";
 let connectIntentPending=sessionStorage.getItem(connectIntentKey)==="1";
 const connectQuery=new URLSearchParams(location.search);
 if(connectIntentPending||connectQuery.get("connect")==="openrouter")provider.value="openrouter";
 if(connectQuery.has("connect")){
  connectQuery.delete("connect");
  const nextQuery=connectQuery.toString();
  history.replaceState(null,"",location.pathname+(nextQuery?"?"+nextQuery:"")+location.hash);
 }
 const controls=Array.from(form.querySelectorAll("input,select,button"));
 const setControlsEnabled=enabled=>controls.forEach(control=>{control.disabled=!enabled;});
 setControlsEnabled(false);
 const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 function renderSavedConnections(keys){
  savedKeys=keys;
  list.replaceChildren();
  if(!keys.length){const empty=document.createElement("p");empty.className="form-hint";empty.textContent="No provider connections saved yet.";list.append(empty);return;}
  for(const key of keys){
   const row=document.createElement("div");row.className="key-row";
   const identity=document.createElement("div");identity.className="provider-key-identity";
   const icon=window.AshenProviderIcons?.createImage(key.provider,28);if(icon)identity.append(icon);
   const details=document.createElement("div"),name=document.createElement("strong");name.textContent=key.provider+(key.authMethod==="oauth"?" · OAuth":"");
   const meta=document.createElement("div");meta.className="form-hint";
   const observed=credentialHealth.get(key.provider+":"+key.credentialId);
   const healthLabel=observed?(observed.state==="not_tested"?"Health not tested":observed.state.replaceAll("_"," ")+(observed.successRatePercent===null?"":" · "+observed.successRatePercent+"% success")+(observed.lastLatencyMs===null?"":" · "+observed.lastLatencyMs+" ms")+(observed.cooldownRemainingSeconds>0?" · cooldown "+observed.cooldownRemainingSeconds+"s":"")):"Health not available";
   meta.textContent=(key.enabled===false?"Disabled · ":"")+(key.lastError?"Last test/request failed · ":key.status==="error"?"Needs attention · ":"Saved · ")+(key.priority>0?"Priority "+key.priority+" · ":"")+(key.credentialId?"Credential "+key.credentialId.slice(0,8)+" · ":"")+
    healthLabel+" · added "+(key.createdAt?new Date(key.createdAt*1000).toLocaleDateString():"date unavailable")+
    (key.lastUsed?" · last used "+new Date(key.lastUsed*1000).toLocaleString():" · not used yet");
   details.append(name,meta);identity.append(details);
   const actions=document.createElement("div");actions.className="key-actions";
   if(key.credentialId&&key.authMethod!=="oauth"){
    const test=document.createElement("button");test.type="button";test.className="btn btn-secondary btn-sm";test.textContent="Test key";
    test.addEventListener("click",()=>testCredential(key,test));actions.append(test);
    const primary=document.createElement("button");primary.type="button";primary.className="btn btn-secondary btn-sm";primary.textContent="Make primary";
    primary.addEventListener("click",()=>updateCredential(key,{makePrimary:true}));actions.append(primary);
    const toggle=document.createElement("button");toggle.type="button";toggle.className="btn btn-secondary btn-sm";toggle.textContent=key.enabled===false?"Enable":"Disable";
    toggle.addEventListener("click",()=>updateCredential(key,{enabled:key.enabled===false}));actions.append(toggle);
    const remove=document.createElement("button");remove.type="button";remove.className="btn btn-danger btn-sm";remove.textContent="Remove";
    remove.addEventListener("click",()=>removeCredential(key));actions.append(remove);
   }else{
    const remove=document.createElement("button");remove.type="button";remove.className="btn btn-danger btn-sm";remove.textContent="Remove connection";
    remove.addEventListener("click",()=>removeProvider(key.provider));actions.append(remove);
   }
   row.append(identity,actions);list.append(row);
  }
 }
 async function request(path,options={}){const r=await fetch(api+path,{...options,credentials:"include",cache:"no-store",headers:{...(options.headers||{}),...(options.body?{"Content-Type":"application/json"}:{})}});const text=await r.text();let data={};try{data=JSON.parse(text)}catch{}if(!r.ok)throw Object.assign(new Error(data.error||data.message||text||"Request failed"),{status:r.status,data});return data;}
 function updateProviderMode(){const isOpenRouter=provider.value==="openrouter";oauthPanel.hidden=!isOpenRouter;window.AshenProviderIcons?.refresh(provider);if(isOpenRouter){oauthStatus.textContent=oauthState==="connected"?"OpenRouter is authorized for this Discord account.":oauthState==="unavailable"?"OAuth status is temporarily unavailable. You can retry or use a manual API key.":"Authorize your OpenRouter account with one click.";oauthButton.textContent=oauthState==="connected"?"Reconnect OpenRouter":"Authorize with OpenRouter";}}

 const mediaService=document.getElementById("media-service"),mediaProvider=document.getElementById("media-provider"),mediaModel=document.getElementById("media-model"),mediaKey=document.getElementById("media-api-key"),mediaAccount=document.getElementById("media-account-id"),mediaAccountGroup=document.getElementById("media-account-group"),mediaBrand=document.getElementById("media-provider-brand"),mediaLogo=document.getElementById("media-provider-logo"),mediaStatus=document.getElementById("media-provider-status"),mediaTest=document.getElementById("media-test"),mediaSave=document.getElementById("media-save"),mediaRemove=document.getElementById("media-remove");
 let mediaCatalog={image:[],voice:[]},mediaConnections={},mediaTestTicket="";
 function selectedMediaProvider(){return mediaCatalog[mediaService.value]?.find(item=>item.id===mediaProvider.value)||null;}
 function renderMediaProviderOptions(preferred){
  const service=mediaService.value,items=mediaCatalog[service]||[];
  mediaProvider.replaceChildren();
  const empty=document.createElement("option");empty.value="";empty.textContent="Choose provider";mediaProvider.append(empty);
  for(const item of items){const option=document.createElement("option");option.value=item.id;option.textContent=item.name;mediaProvider.append(option);}
  const saved=mediaConnections[service]||{};
  mediaProvider.value=(preferred&&items.some(item=>item.id===preferred)?preferred:(saved.provider||""));
  renderMediaModelOptions();
 }
 function renderMediaModelOptions(preferred){
  const item=selectedMediaProvider();mediaModel.replaceChildren();
  const empty=document.createElement("option");empty.value="";empty.textContent="Choose model";mediaModel.append(empty);
  for(const model of item?.models||[]){const option=document.createElement("option");option.value=model.id;option.textContent=model.label+" ("+model.id+")";mediaModel.append(option);}
  const saved=mediaConnections[mediaService.value]||{};
  mediaModel.value=(preferred&&item?.models?.some(model=>model.id===preferred)?preferred:(saved.provider===item?.id?saved.model||"":""));
  mediaAccountGroup.hidden=mediaProvider.value!=="cloudflare";
  mediaBrand.textContent=item?item.description:"";if(mediaLogo){const registry=window.AshenProviderIcons;const logoUrl=item?.logoUrl||(registry&&(registry.iconUrl(item?.id)||registry.iconUrl(item?.name)))||"";mediaLogo.hidden=!logoUrl;if(logoUrl){mediaLogo.src=logoUrl;mediaLogo.alt=(item?.name||item?.id||"Provider")+" logo";}else{mediaLogo.removeAttribute("src");mediaLogo.alt="";}}
  const configured=saved.provider===mediaProvider.value&&saved.provider;
  mediaRemove.hidden=!configured;
  if(configured){
   mediaStatus.textContent=(saved.credentialConfigured?"Encrypted credential saved. ":"")+
    (saved.requestTestPassed?"Last exact-model generation test passed. ":"No successful test recorded. ")+
    (saved.verifiedAt?"Last test: "+new Date(saved.verifiedAt*1000).toLocaleString()+". ":"")+
    "Billing is not verified.";
  }else mediaStatus.textContent="Choose a provider and model. Existing Discord /setup settings appear here when configured for this account.";
 }
 async function loadMediaProviders(){
  if(!csrf||!mediaService)return;
  try{const data=await request("/api/v1/dashboard/media-providers");mediaCatalog=data.providers||mediaCatalog;mediaConnections=data.connections||{};renderMediaProviderOptions();}
  catch(e){mediaStatus.textContent="Media provider settings unavailable: "+e.message;}
 }
 function mediaPayload(){return {provider:mediaProvider.value,model:mediaModel.value,apiKey:mediaKey.value,accountId:mediaAccount.value};}
 async function testMediaProvider(){
  if(!mediaProvider.value||!mediaModel.value){mediaStatus.textContent="Choose a provider and model first.";return;}
  mediaTest.disabled=true;mediaStatus.textContent="Sending one real test generation request. This may consume quota…";
  try{const result=await request("/api/v1/dashboard/media-providers/"+encodeURIComponent(mediaService.value)+"/test",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify(mediaPayload())});mediaTestTicket=result.testTicket||"";mediaStatus.textContent="Test passed for "+result.provider+" / "+result.model+". You can save this exact setup for three minutes without another generation request. Billing remains unverified.";}
  catch(e){mediaStatus.textContent="Test failed; nothing was saved. "+e.message;}
  finally{mediaTest.disabled=false;}
 }
 async function saveMediaProvider(){
  if(!mediaProvider.value||!mediaModel.value){mediaStatus.textContent="Choose a provider and model first.";return;}
  if(!confirm("Save this "+mediaService.value+" setup? A recent exact-match test will be reused; otherwise AshenAI will send one real generation request that may consume quota or incur charges."))return;
  mediaSave.disabled=true;mediaStatus.textContent="Testing, then encrypting and saving…";
  try{const payload=mediaPayload();payload.testTicket=mediaTestTicket;const result=await request("/api/v1/dashboard/media-providers/"+encodeURIComponent(mediaService.value),{method:"PUT",headers:{"X-CSRF-Token":csrf},body:JSON.stringify(payload)});mediaTestTicket="";mediaKey.value="";mediaAccount.value="";mediaStatus.textContent="Saved and synchronized with Discord /setup for this account. Exact-model test passed; billing remains unverified.";await loadMediaProviders();}
  catch(e){mediaStatus.textContent="Could not save media provider. "+e.message;}
  finally{mediaSave.disabled=false;}
 }
 async function removeMediaProvider(){
  if(!confirm("Remove this personal "+mediaService.value+" provider connection? This also removes it from your Discord /setup configuration."))return;
  mediaRemove.disabled=true;
  try{await request("/api/v1/dashboard/media-providers/"+encodeURIComponent(mediaService.value),{method:"DELETE",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({})});mediaKey.value="";mediaAccount.value="";mediaStatus.textContent="Connection removed from dashboard and Discord /setup.";await loadMediaProviders();}
  catch(e){mediaStatus.textContent="Could not remove connection: "+e.message;}
  finally{mediaRemove.disabled=false;}
 }
 mediaService?.addEventListener("change",()=>{mediaTestTicket="";renderMediaProviderOptions();});
 mediaProvider?.addEventListener("change",()=>{mediaTestTicket="";renderMediaModelOptions();});
 mediaModel?.addEventListener("change",()=>{mediaTestTicket="";});
 mediaKey?.addEventListener("input",()=>{mediaTestTicket="";});
 mediaAccount?.addEventListener("input",()=>{mediaTestTicket="";});
 mediaTest?.addEventListener("click",testMediaProvider);
 mediaSave?.addEventListener("click",saveMediaProvider);
 mediaRemove?.addEventListener("click",removeMediaProvider);
 async function load(){setControlsEnabled(false);save.disabled=true;if(backupKeysEnabled)backupKeysEnabled.disabled=true;try{const me=await request("/api/v1/me");csrf=me.csrfToken||"";await loadMediaProviders();const backupSettings=await request("/api/v1/dashboard/backup-key-settings");if(backupKeysEnabled)backupKeysEnabled.checked=backupSettings.enabled!==false;if(backupKeysStatus)backupKeysStatus.textContent=backupSettings.enabled===false?"Automatic backup-key attempts are off. AshenAI will use only the first enabled key per provider.":"Automatic backup-key attempts are on. Enabled saved keys are tried in priority order.";const billing=await request("/api/v1/dashboard/ai-mode");aiMode.value=billing.mode||"free";currentBillingMode=aiMode.value;aiModeStatus.textContent=billing.description||"Free mode is the default.";const data=await request("/api/v1/dashboard/keys");oauthState=data.oauth?.status||"not_connected";const keys=data.keys||[];listStatus.textContent=keys.length+" saved connection"+(keys.length===1?"":"s")+". Keys are masked and never displayed.";renderSavedConnections(keys);loadProviderHealth();loadProviderAttemptHistory();loadProviderQuotaStatus();loadProviderUsage();loadUsageLimits();setControlsEnabled(true);save.disabled=false;if(backupKeysEnabled)backupKeysEnabled.disabled=false;updateProviderMode();if(connectIntentPending){sessionStorage.removeItem(connectIntentKey);connectIntentPending=false;if(oauthState!=="connected")oauthStatus.textContent="Discord sign-in complete. Review and click Authorize with OpenRouter to continue.";}if(new URLSearchParams(location.search).get("connected")==="openrouter"){oauthStatus.textContent="OpenRouter authorization completed. Your encrypted key is connected.";history.replaceState(null,"",location.pathname);}}catch(e){
  csrf="";setControlsEnabled(false);save.disabled=true;if(backupKeysEnabled)backupKeysEnabled.disabled=true;
  if(e.status===401){
   if(backupKeysStatus)backupKeysStatus.textContent="Sign in with Discord to view and manage your backup-key preference.";
   if(aiModeStatus)aiModeStatus.textContent="Sign in with Discord to view your Free/Paid billing mode.";
   provider.value="openrouter";oauthPanel.hidden=false;oauthButton.hidden=false;oauthButton.disabled=false;
   oauthButton.textContent="Sign in with Discord to connect OpenRouter";
   oauthStatus.textContent="Sign in with Discord to access your private provider settings.";
   listStatus.textContent="Sign in with Discord to view and manage your saved provider connections.";
  }else{
   if(backupKeysStatus)backupKeysStatus.textContent="Could not load backup-key preference: "+e.message;
   listStatus.textContent=e.message;
  }
 }}

 backupKeysEnabled?.addEventListener("change",async()=>{if(!csrf)return;const desired=backupKeysEnabled.checked;backupKeysEnabled.disabled=true;if(backupKeysStatus)backupKeysStatus.textContent="Saving preference…";try{const result=await request("/api/v1/dashboard/backup-key-settings",{method:"PUT",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({enabled:desired})});backupKeysEnabled.checked=result.enabled;if(backupKeysStatus)backupKeysStatus.textContent=result.enabled?"Automatic backup-key attempts are on. Enabled saved keys are tried in priority order.":"Automatic backup-key attempts are off. AshenAI will use only the first enabled key per provider.";}catch(e){backupKeysEnabled.checked=!desired;if(backupKeysStatus)backupKeysStatus.textContent="Could not save preference: "+e.message;}finally{backupKeysEnabled.disabled=!csrf;}});
 const discoverButton=document.getElementById("discover-models"),discoveredModels=document.getElementById("discovered-models"),discoveryStatus=document.getElementById("model-discovery-status");
 discoverButton?.addEventListener("click",async()=>{
  const apiKey=document.getElementById("apiKey").value,selectedProvider=provider.value;
  if(!csrf){discoveryStatus.textContent="Sign in with Discord before discovering models.";return;}
  if(!selectedProvider){discoveryStatus.textContent="Choose a provider first.";return;}
  if(!apiKey){discoveryStatus.textContent="Enter your provider API key first. It is used only for this discovery request and is not saved.";return;}
  discoverButton.disabled=true;discoveryStatus.textContent="Requesting the model list with your personal key…";discoveredModels.hidden=true;discoveredModels.replaceChildren();
  try{
   const result=await request("/api/v1/dashboard/providers/models",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({provider:selectedProvider,apiKey})});
   const items=result.models||[];
   discoveredModels.replaceChildren();
   const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Choose a discovered model";discoveredModels.append(placeholder);
   for(const item of items){
    const option=document.createElement("option");option.value=item.id;
    option.textContent=item.id+" · "+(item.source==="live"?"Live":"Curated")+" · "+(item.freeEligible?"Free allow-listed":"Not Free allow-listed");
    discoveredModels.append(option);
   }
   discoveredModels.hidden=!items.length;
   discoveryStatus.textContent=(result.message||"Model discovery complete.")+" "+items.length+" models shown. Free eligibility is only based on AshenAI's curated allow-list; billing is not verified.";
  }catch(e){discoveryStatus.textContent=e.data?.diagnostic?.nextAction||e.message;}
  finally{discoverButton.disabled=false;}
 });
 discoveredModels?.addEventListener("change",()=>{if(discoveredModels.value)document.getElementById("model").value=discoveredModels.value;});
 provider.addEventListener("change",updateProviderMode);
 aiMode.addEventListener("change",async()=>{aiMode.disabled=true;aiModeStatus.textContent="Saving billing mode…";try{const result=await request("/api/v1/dashboard/ai-mode",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({mode:aiMode.value})});currentBillingMode=result.mode||aiMode.value;aiMode.value=currentBillingMode;aiModeStatus.textContent=result.description||"Billing mode saved.";renderModelRecommendations();}catch(e){aiModeStatus.textContent=e.message;try{const current=await request("/api/v1/dashboard/ai-mode");aiMode.value=current.mode||"free";}catch{aiMode.value="free";}}finally{aiMode.disabled=!csrf;}});
 async function startOpenRouterOAuth(){if(!csrf){sessionStorage.setItem(connectIntentKey,"1");window.location.assign(api+"/auth/discord");return;}oauthButton.disabled=true;oauthStatus.textContent="Preparing secure OpenRouter authorization…";try{const result=await request("/api/v1/dashboard/openrouter/oauth/start",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({})});if(!result.authUrl||!result.authUrl.startsWith("https://"))throw new Error("The authorization service returned an invalid link.");sessionStorage.removeItem(connectIntentKey);window.location.assign(result.authUrl);}catch(e){sessionStorage.removeItem(connectIntentKey);oauthStatus.textContent=e.message;oauthButton.disabled=false;}}
 oauthButton.addEventListener("click",startOpenRouterOAuth);
 form.addEventListener("submit",async e=>{e.preventDefault();if(!csrf){status.textContent="Sign in with Discord before saving a provider key.";return;}save.disabled=true;status.textContent="Sending one small test request to your selected model…";try{const payload={provider:provider.value,model:document.getElementById("model").value.trim(),apiKey:document.getElementById("apiKey").value};const result=await request("/api/v1/dashboard/keys",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify(payload)});document.getElementById("apiKey").value="";const d=result.diagnostic||{};status.textContent="Connected · "+(d.protocol||"provider API")+" · "+(d.latencyMs??"—")+" ms · inference passed"+(d.usageReported?" · usage reported":" · usage not reported")+". Billing/free eligibility is not verified. "+(d.note||"");await load();}catch(err){const d=err.data?.diagnostic;if(d){status.textContent="Connection test: "+d.category.replaceAll("_"," ")+" · HTTP "+(d.httpStatus??"network")+". "+d.nextAction+" Billing/free eligibility remains unverified.";}else status.textContent=err.message;}finally{save.disabled=!csrf;}});
 const healthRefresh=document.getElementById("refresh-provider-health"),healthStatus=document.getElementById("provider-health-status"),healthList=document.getElementById("provider-health-list");
 async function loadProviderHealth(){
  if(!healthStatus||!csrf)return;
  healthStatus.textContent="Loading observed connection health…";
  try{
   const result=await request("/api/v1/dashboard/provider-health");
   healthList.replaceChildren();
   const entries=Object.entries(result.providers||{});
   credentialHealth=new Map((result.credentials||[]).map(item=>[item.provider+":"+item.credentialId,item]));
   renderSavedConnections(savedKeys);
   if(failedProviderSelect){
    const selected=failedProviderSelect.value;
    failedProviderSelect.replaceChildren();
    const any=document.createElement("option");any.value="";any.textContent="Find alternatives generally";failedProviderSelect.append(any);
    for(const [name] of entries){const option=document.createElement("option");option.value=name;option.textContent=name;failedProviderSelect.append(option);}
    if(entries.some(([name])=>name===selected))failedProviderSelect.value=selected;
   }
   if(!entries.length){healthStatus.textContent="No saved provider credentials or runtime observations yet.";return;}
   for(const [name,item] of entries){
    const row=document.createElement("div");row.className="provider-health-row";
    const identity=document.createElement("strong");identity.textContent=name;
    const state=document.createElement("span");state.className="provider-health-state";state.textContent=item.state.replaceAll("_"," ");
    const metrics=document.createElement("p");metrics.className="form-hint";
    metrics.textContent=item.requests+" requests · "+item.successes+" successful · "+item.failures+" failed · "+(item.successRatePercent===null?"success rate unavailable":item.successRatePercent+"% success")+" · "+(item.lastLatencyMs===null?"latency unavailable":item.lastLatencyMs+" ms last request")+(item.lastStatus?" · last HTTP "+item.lastStatus:"")+(item.coolingDown?" · circuit cooling down":"");
    row.append(identity,state,metrics);healthList.append(row);
   }
   healthStatus.textContent="Process-memory observations only. They reset when AshenAI restarts and do not predict future availability or verify provider billing.";
  }catch(e){healthStatus.textContent="Connection health unavailable: "+e.message;}
 }

 const quotaRefresh=document.getElementById("refresh-provider-quota"),quotaStatus=document.getElementById("provider-quota-status"),quotaList=document.getElementById("provider-quota-list");
 async function loadProviderQuotaStatus(){
  if(!quotaStatus||!csrf)return;
  quotaStatus.textContent="Loading provider quota signals…";
  try{
   const result=await request("/api/v1/dashboard/provider-quota-status");
   quotaList.replaceChildren();
   const entries=Array.isArray(result.credentials)?result.credentials:[];
   if(!entries.length){quotaStatus.textContent="No provider quota signals have been observed in your recent dashboard requests.";return;}
   for(const item of entries){
    const card=document.createElement("div");card.className="provider-health-row";
    const heading=document.createElement("div");heading.className="provider-health-heading";
    const title=document.createElement("strong");title.textContent=item.provider+" · credential "+item.credentialId;
    const state=document.createElement("span");state.className="provider-health-state";state.textContent=(item.state||"not reported").replaceAll("_"," ");
    heading.append(title,state);card.append(heading);
    const message=document.createElement("p");message.className="form-hint";message.textContent=item.message||"No quota details.";card.append(message);
    const details=[];
    if(item.httpStatus)details.push("HTTP "+item.httpStatus);
    if(item.model)details.push("model "+item.model);
    const q=item.quota||{};
    for(const [field,label] of [["requestsRemaining","requests remaining"],["requestsLimit","request limit"],["requestsReset","request reset value"],["tokensRemaining","tokens remaining"],["tokensLimit","token limit"],["tokensReset","token reset value"]]){
     if(q[field]!==undefined)details.push(label+": "+q[field]);
    }
    if(item.retryAfterSeconds!==null&&item.retryAfterSeconds!==undefined)details.push("retry after "+item.retryAfterSeconds+"s");
    if(item.timestamp)details.push("observed "+new Date(item.timestamp*1000).toLocaleString());
    const meta=document.createElement("p");meta.className="form-hint";meta.textContent=details.length?details.join(" · "):"Provider did not expose quota counters or a retry window.";card.append(meta);
    quotaList.append(card);
   }
   quotaStatus.textContent=entries.length+" recent credential signal"+(entries.length===1?"":"s")+". Remaining values are provider-reported only; billing is not verified.";
  }catch(e){quotaStatus.textContent="Provider quota status unavailable: "+e.message;}
 }
 const attemptRefresh=document.getElementById("refresh-provider-attempts"),attemptStatus=document.getElementById("provider-attempt-history-status"),attemptList=document.getElementById("provider-attempt-history-list");
 async function loadProviderAttemptHistory(){
  if(!attemptStatus||!csrf)return;
  attemptStatus.textContent="Loading recent request attempts…";
  try{
   const result=await request("/api/v1/dashboard/provider-attempt-history");
   attemptList.replaceChildren();
   const events=Array.isArray(result.events)?result.events:[];
   if(!events.length){attemptStatus.textContent="No dashboard AI requests have been recorded yet.";return;}
   for(const event of events){
    const card=document.createElement("div");card.className="provider-health-row";
    const heading=document.createElement("div");heading.className="provider-health-heading";
    const title=document.createElement("strong");title.textContent=(event.outcome==="success"?"Successful request":"Failed request")+" · "+(event.usedProvider||event.requestedProvider||"Provider unavailable");
    const when=document.createElement("span");when.className="form-hint";when.textContent=event.timestamp?new Date(event.timestamp*1000).toLocaleString():"Time unavailable";
    heading.append(title,when);card.append(heading);
    const model=document.createElement("p");model.className="form-hint";model.textContent=(event.usedModel||event.requestedModel||"model not recorded")+" · requested "+(event.requestedProvider||"provider not recorded")+" / "+(event.requestedModel||"model not recorded");
    card.append(model);
    const attempts=Array.isArray(event.attempts)?event.attempts:[];
    for(const attempt of attempts){
     const line=document.createElement("p");line.className="form-hint";
     line.textContent=(attempt.outcome==="success"?"✓":"✕")+" "+attempt.provider+" · "+attempt.model+" · credential "+(attempt.credentialId||"not reported")+" · "+(attempt.status?"HTTP "+attempt.status:"no HTTP error")+" · "+(attempt.latencyMs??"—")+" ms";
     card.append(line);
    }
    attemptList.append(card);
   }
   attemptStatus.textContent="Showing "+events.length+" most recent dashboard AI request"+(events.length===1?"":"s")+". Credential IDs are labels only; secrets and prompts are not included.";
  }catch(e){attemptStatus.textContent="Request history unavailable: "+e.message;}
 }
 const usageRefresh=document.getElementById("refresh-provider-usage"),usageStatus=document.getElementById("provider-usage-status"),usageSummary=document.getElementById("provider-usage-summary");
 const usageProviders=document.getElementById("provider-usage-providers"),usageModels=document.getElementById("provider-usage-models"),usageCredentials=document.getElementById("provider-usage-credentials");
 const usageLimitFields={dailyRequests:document.getElementById("limit-daily-requests"),monthlyRequests:document.getElementById("limit-monthly-requests"),dailyTokens:document.getElementById("limit-daily-tokens"),monthlyTokens:document.getElementById("limit-monthly-tokens")};
 const usageStopAtLimit=document.getElementById("usage-stop-at-limit"),usageLimitsSave=document.getElementById("save-usage-limits"),usageLimitsStatus=document.getElementById("usage-limits-status");

 const formatCount=value=>Number(value||0).toLocaleString();
 function renderUsageBreakdown(target,items,kind){
  if(!target)return;
  target.replaceChildren();
  const entries=Object.entries(items||{}).sort((a,b)=>(b[1].requests||b[1].attempts||0)-(a[1].requests||a[1].attempts||0)).slice(0,8);
  if(!entries.length){const empty=document.createElement("p");empty.className="form-hint";empty.textContent="No recorded usage yet.";target.append(empty);return;}
  for(const [name,value] of entries){
   const line=document.createElement("p");line.className="form-hint";
   const label=kind==="credentials"?(name.split("|")[0]+" · credential "+name.split("|").slice(1).join("|")):name.replace("|"," · ");
   const count=kind==="credentials"?(value.attempts||0)+" attempts":(value.requests||0)+" requests";
   line.textContent=label+" — "+count+" · "+formatCount(value.inputTokens)+" input / "+formatCount(value.outputTokens)+" output tokens";
   target.append(line);
  }
 }

 function renderUsageLimitSnapshot(result){
  const labels={dailyRequests:"Today requests",monthlyRequests:"This month requests",dailyTokens:"Today reported tokens",monthlyTokens:"This month reported tokens"};
  const lines=Object.entries(result.progress||{}).map(([key,item])=>{
   const limit=item.limit?formatCount(item.limit):"off";
   return labels[key]+": "+formatCount(item.used)+" / "+limit+(item.enabled?" ("+item.percent+"%)":"");
  });
  const reached=(result.reached||[]).length;
  const threshold=result.warningPercent;
  usageLimitsStatus.textContent=(reached?"Limit reached · ":"")+(threshold?"Usage warning at "+threshold+"%. ":"")+lines.join(" · ")+" · UTC";
 }
 async function loadUsageLimits(){
  if(!usageLimitsStatus||!csrf)return;
  usageLimitsStatus.textContent="Loading usage limits…";
  try{
   const result=await request("/api/v1/dashboard/usage-limits");
   for(const [key,field] of Object.entries(usageLimitFields)){if(field)field.value=String(result.limits?.[key]??0);}
   if(usageStopAtLimit)usageStopAtLimit.checked=result.limits?.stopAtLimit!==false;
   renderUsageLimitSnapshot(result);
  }catch(e){usageLimitsStatus.textContent="Usage limits unavailable: "+e.message;}
 }
 async function saveUsageLimits(){
  if(!csrf)return;
  const payload={stopAtLimit:!!usageStopAtLimit?.checked};
  for(const [key,field] of Object.entries(usageLimitFields)){
   const raw=field?.value??"0",value=Number(raw);
   if(!/^\d+$/.test(raw)||!Number.isSafeInteger(value)||value<0){usageLimitsStatus.textContent="Enter whole numbers of 0 or more for every limit.";return;}
   payload[key]=value;
  }
  usageLimitsSave.disabled=true;usageLimitsStatus.textContent="Saving usage limits…";
  try{
   const result=await request("/api/v1/dashboard/usage-limits",{method:"PUT",headers:{"X-CSRF-Token":csrf},body:JSON.stringify(payload)});
   renderUsageLimitSnapshot(result);
  }catch(e){usageLimitsStatus.textContent="Could not save usage limits: "+e.message;}
  finally{usageLimitsSave.disabled=false;}
 }
 async function loadProviderUsage(){
  if(!usageStatus||!csrf)return;
  usageStatus.textContent="Loading token usage…";
  try{
   const result=await request("/api/v1/dashboard/provider-usage");
   const current=result.periods?.currentMonth||{},recent=result.periods?.last30Days||{};
   usageSummary.replaceChildren();
   const cards=[
    ["Requests this month",current.requests],["Successful",current.successes],["Failed",current.failures],
    ["Input tokens (reported)",current.inputTokens],["Output tokens (reported)",current.outputTokens],
    ["Requests with reported usage",current.reportedUsageRequests]
   ];
   for(const [label,value] of cards){
    const card=document.createElement("div");card.className="usage-summary-card";
    const title=document.createElement("span");title.className="form-hint";title.textContent=label;
    const number=document.createElement("strong");number.textContent=formatCount(value);
    card.append(title,number);usageSummary.append(card);
   }
   renderUsageBreakdown(usageProviders,recent.providers,"providers");
   renderUsageBreakdown(usageModels,recent.models,"models");
   renderUsageBreakdown(usageCredentials,recent.credentials,"credentials");
   usageStatus.textContent="Current month totals · "+result.timezone+" · last 30 days breakdown · retained for "+result.retentionDays+" days. "+(recent.reportedUsageRequests||0)+" of "+(recent.successes||0)+" successful recent requests reported token usage.";
  }catch(e){usageStatus.textContent="Usage analytics unavailable: "+e.message;}
 }
 usageRefresh?.addEventListener("click",()=>loadProviderUsage());
 usageLimitsSave?.addEventListener("click",saveUsageLimits);
 attemptRefresh?.addEventListener("click",()=>loadProviderAttemptHistory());
 quotaRefresh?.addEventListener("click",()=>loadProviderQuotaStatus());
 healthRefresh?.addEventListener("click",()=>loadProviderHealth());
 const fallbackButton=document.getElementById("find-provider-alternatives"),fallbackStatus=document.getElementById("provider-fallback-status"),fallbackList=document.getElementById("provider-fallback-list"),failedProviderSelect=document.getElementById("failed-provider");
 async function loadFallbackRecommendations(){
  if(!csrf||!fallbackButton)return;
  fallbackButton.disabled=true;fallbackStatus.textContent="Checking your saved connections and current billing policy…";fallbackList.replaceChildren();
  try{
   const result=await request("/api/v1/dashboard/provider-fallback-recommendations",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({failedProvider:failedProviderSelect.value||null})});
   const items=result.recommendations||[];
   if(!items.length){fallbackStatus.textContent="No eligible saved alternative was found for "+result.mode+" mode. No provider was changed.";return;}
   for(const item of items){
    const card=document.createElement("div");card.className="provider-fallback-card";
    const title=document.createElement("strong");title.textContent=item.provider+" · "+item.model;
    const state=document.createElement("span");state.className="provider-health-state";state.textContent=item.observedState.replaceAll("_"," ");
    const reason=document.createElement("p");reason.className="form-hint";reason.textContent=item.reason;
    const use=document.createElement("button");use.type="button";use.className="btn btn-secondary btn-sm";use.textContent="Review this provider";
    use.addEventListener("click",()=>{provider.value=item.provider;document.getElementById("model").value=item.model;updateProviderMode();document.getElementById("catalog-selection-status").textContent="Alternative selected for review. Save/test it yourself; no routing or billing settings were changed.";window.scrollTo({top:0,behavior:"smooth"});});
    card.append(title,state,reason,use);fallbackList.append(card);
   }
   fallbackStatus.textContent="Suggestions use only your saved connections and "+result.mode+" policy. Choose Review to populate the form; nothing is switched automatically.";
  }catch(e){fallbackStatus.textContent="Could not generate alternatives: "+e.message;}
  finally{fallbackButton.disabled=false;}
 }
 fallbackButton?.addEventListener("click",loadFallbackRecommendations);
 async function updateCredential(key,changes){try{await request("/api/v1/dashboard/keys/"+encodeURIComponent(key.provider)+"/"+encodeURIComponent(key.credentialId),{method:"PUT",headers:{"X-CSRF-Token":csrf},body:JSON.stringify(changes)});listStatus.textContent="Credential settings updated.";await load();}catch(e){listStatus.textContent=e.message;}}
 async function testCredential(key,button){if(!confirm("Test this exact saved key with one small inference request? This may consume provider quota or incur charges. It will not switch keys or billing mode."))return;button.disabled=true;listStatus.textContent="Testing the selected key only…";try{const result=await request("/api/v1/dashboard/keys/"+encodeURIComponent(key.provider)+"/"+encodeURIComponent(key.credentialId)+"/test",{method:"POST",headers:{"X-CSRF-Token":csrf},body:JSON.stringify({})});const d=result.diagnostic||{};const v=d.modelVerification||{};listStatus.textContent="Key test passed · text "+(v.textGeneration||"not verified")+" · streaming "+(v.streaming||"not verified")+" · tools "+(v.toolCalling||"not tested")+" · vision "+(v.vision||"not tested")+" · JSON "+(v.jsonSchema||"not tested")+" · billing not verified.";await load();}catch(e){listStatus.textContent=e.data?.diagnostic?.nextAction||e.message;await load();}finally{button.disabled=false;}}
 async function removeCredential(key){if(!confirm("Permanently remove this "+key.provider+" API key? Other keys for this provider will remain."))return;try{await request("/api/v1/dashboard/keys/"+encodeURIComponent(key.provider)+"/"+encodeURIComponent(key.credentialId),{method:"DELETE",headers:{"X-CSRF-Token":csrf}});listStatus.textContent="Selected credential removed.";await load();}catch(e){listStatus.textContent=e.message;}}
 async function removeProvider(name){if(!confirm("Remove the entire "+name+" connection, including all saved keys?"))return;try{await request("/api/v1/dashboard/keys/"+encodeURIComponent(name),{method:"DELETE",headers:{"X-CSRF-Token":csrf}});listStatus.textContent="Provider connection removed.";await load();}catch(e){listStatus.textContent=e.message;}}
 load();
 loadMediaProviders();
 loadProviderCatalog();
})();