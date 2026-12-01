import {useEffect,useRef,useState} from 'react';
import {api} from '../services/api';

const prompts = [
 'My projector is not working', 'I cannot connect to Wi-Fi', 'My Zoom camera is not working',
 'I cannot log into Canvas', 'My microphone is not working', 'I need to reset my password',
];
const modes = {'knowledge-based':'Knowledge-based support',ai:'AI-powered support','ai-web':'AI-powered support with web retrieval'};

function SourceLinks({sources,label}){
 if(!sources?.length)return null;
 return <div className="assistant-links"><b>{label}</b>
  <ul>{sources.map(source=><li key={source.url}><a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a></li>)}</ul>
 </div>;
}

export default function SupportAssistant({userId,onDraft,completedConversation}){
 const storageKey=`sr_assistant_${userId}`;
 const [id,setId]=useState(()=>Number(sessionStorage.getItem(storageKey))||null);
 const [messages,setMessages]=useState([]);
 const [input,setInput]=useState('');
 const [outcome,setOutcome]=useState('open');
 const [busy,setBusy]=useState(()=>Boolean(id));
 const [error,setError]=useState('');
 const log=useRef(null);
 const initialId=useRef(id);
 const latest=messages.at(-1);
 const guidance=messages.some(item=>item.steps?.length);
 const closed=outcome==='resolved'||outcome==='ticket_created'||Boolean(id&&completedConversation===id);

 useEffect(()=>{
  if(!initialId.current)return;
  let current=true;
  api(`/portal/assistant/${initialId.current}`).then(data=>{
   if(current){setMessages(data.messages);setOutcome(data.outcome)}
  }).catch(reason=>{
   if(current){sessionStorage.removeItem(storageKey);setId(null);setError(reason.message)}
  }).finally(()=>{if(current)setBusy(false)});
  return()=>{current=false};
 },[storageKey]);

 useEffect(()=>{
  if(log.current)log.current.scrollTop=log.current.scrollHeight;
 },[messages,busy]);

 async function ask(text){
  const message=text.trim();
  if(!message||busy||closed)return;
  setBusy(true);setError('');setInput('');
  setMessages(previous=>[...previous,{role:'user',text:message}]);
  try{
   const answer=await api('/portal/assistant',{method:'POST',body:JSON.stringify({message,conversation_id:id})});
   setId(answer.conversation_id);
   sessionStorage.setItem(storageKey,String(answer.conversation_id));
   setMessages(previous=>[...previous,{role:'assistant',...answer}]);
  }catch(reason){
   setError(reason.message);setInput(message);setMessages(previous=>previous.slice(0,-1));
  }finally{setBusy(false)}
 }

 async function action(kind){
  if(!id||busy||closed)return;
  setBusy(true);setError('');
  try{
   const result=await api(`/portal/assistant/${id}/${kind}`,{method:'POST'});
   setOutcome(result.outcome);
   if(result.draft)onDraft({...result.draft,assistant_conversation_id:id});
  }catch(reason){setError(reason.message)}
  finally{setBusy(false)}
 }

 function restart(){
  sessionStorage.removeItem(storageKey);
  setId(null);setMessages([]);setInput('');setOutcome('open');setError('');
 }

 return <section className="panel support-assistant">
  <div className="panel-head"><div><h2>SmartResolve Assistant</h2><span>{modes[latest?.mode]||'Knowledge-based support'}</span></div>
   {id&&<button className="secondary compact" type="button" disabled={busy} onClick={restart}>New Conversation</button>}
  </div>
  <div className="chat-window assistant-log" ref={log} role="log" aria-label="Support conversation">
   {!messages.length&&!busy&&<div className="assistant-prompts">
    {prompts.map(prompt=><button className="secondary compact" type="button" key={prompt} onClick={()=>ask(prompt)}>{prompt}</button>)}
   </div>}
   {messages.map((item,index)=><div className={`chat-message ${item.role==='user'?'you':'assistant-message'}`} key={index}>
    <b>{item.role==='user'?'You':'SmartResolve Assistant'}</b>
    <p>{item.text||item.reply}</p>
    {item.steps?.length>0&&<ol>{item.steps.map(step=><li key={step}>{step}</li>)}</ol>}
    {item.question&&<p>{item.question}</p>}
    {item.escalation&&<p>{item.escalation}</p>}
    <SourceLinks sources={item.sources} label="Official sources"/>
    <SourceLinks sources={item.supplemental_sources} label="Related official search results"/>
   </div>)}
   {busy&&<p role="status" className="assistant-progress"><span className="spinner" aria-hidden="true"/> SmartResolve Assistant is working…</p>}
  </div>
  {error&&<div className="error-banner" role="alert">{error}</div>}
  {outcome==='unresolved'&&!closed&&<p role="status">You can add what you tried in chat, or fill the ticket form now.</p>}
  {closed?<p role="status">{outcome==='resolved'?'Marked resolved.':'Support ticket submitted.'}</p>:<>
   <form className="chat-form" onSubmit={event=>{event.preventDefault();ask(input)}}>
    <input aria-label="Describe your IT issue" value={input} maxLength={2000} onChange={event=>setInput(event.target.value)} placeholder="Describe the issue…"/>
    <button disabled={busy||!input.trim()}>Send</button>
   </form>
   {id&&<div className="actions assistant-actions">
    {guidance&&<button className="secondary compact" type="button" disabled={busy} onClick={()=>action('resolved')}>Yes, resolved</button>}
    {guidance&&<button className="secondary compact" type="button" disabled={busy||outcome==='unresolved'} onClick={()=>action('unresolved')}>Still not working</button>}
    <button type="button" disabled={busy} onClick={()=>action('draft')}>Create Support Ticket</button>
   </div>}
  </>}
 </section>;
}
