const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const Axx = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'voice-conversation.js'),'utf8'),{window:{Axx}});
const voice = Axx.voiceConversation;
assert.equal(voice.phraseLength('Sí. Seguimos'),'Sí.'.length);
assert.equal(voice.phraseLength('Cuesta 2.50 euros. Luego sigo'),'Cuesta 2.50 euros.'.length);
assert.equal(voice.phraseLength('El Dr. Pérez llegará pronto. Seguimos'),'El Dr. Pérez llegará pronto.'.length);
assert.equal(voice.phraseLength('Todavía estoy escribiendo'),0);
assert.equal(voice.phraseLength('Texto final',true),11);
assert.equal(voice.phraseLength('x'.repeat(200)),0);
assert.equal(voice.phraseLength('x'.repeat(200),true),200);
const long = 'Esta es una frase larga, ' + 'palabra '.repeat(40);
const size=voice.phraseLength(long);
assert(size>0 && size<=180 && long[size]===' ');
const opening='Los romanos llegaron a la península en el siglo tercero antes de Cristo, y se quedaron mucho tiempo';
assert.equal(voice.phraseLength(opening),0);
assert.equal(opening.slice(0,voice.phraseLength(opening,false,true)).at(-1),',');
assert.equal(voice.phraseLength('Bueno, mira, es que esto',false,true),0);
let endings=0;const reader={state:'waiting',awaitingText:true,onEnded(){endings++;}};
voice.finish(reader);assert.equal(reader.state,'ended');assert.equal(reader.awaitingText,false);assert.equal(endings,1);
voice.finish(reader);assert.equal(endings,1);
const source=fs.readFileSync(path.join(__dirname,'../Axx.html'),'utf8');
assert(!source.includes('startLoadingAudio'));
assert(!source.includes('scripts/conversational-filler.js'));
assert(!source.includes('id="chat-loading-sound"'));
assert(!source.includes('max_tokens: 80'));
// LIVE answers with a short word right away: never the same twice in a row, and all of them before repeating.
Axx.voicePhrases=require('./voice-phrases.js');
const said=Array.from({length:60},()=>voice.leadFor('qué es la fotosíntesis','es',true));
assert(said.every((text,i)=>text&&text.length<=24&&text!==said[i-1]));
assert.equal(new Set(said.slice(0,30)).size,30);
assert(voice.leadFor('what is gravity please','en',true));
// The word fits the question: a doubt about the screen is not answered with «Te explico».
const kind=text=>{const said=voice.leadFor(text,'es',true);return Axx.voicePhrases.find(item=>item.text===said).context;};
for(const [text,context] of [['¿Por qué el cielo es azul?','why_lead'],['Explícame la gravedad','why_lead'],['¿Qué ves en mi pantalla?','look_lead'],['Busca vuelos a Madrid','find_lead'],
 ['¿Cuál es mejor, Word o Docs?','compare_lead'],['¿Cuánto es 15 por 8?','count_lead'],['Redacta una carta','write_lead'],['No, mejor dime cuál es la capital de Francia','correct_lead'],
 ['No sé qué hacer hoy','quick_lead'],['¿Quién descubrió América?','quick_lead']]) assert.equal(kind(text),context,text);
assert(Axx.voicePhrases.filter(item=>item.context==='still_lead').every(item=>!/casi|falta poco|un segundo|cerrando/i.test(item.text)));
for(const item of Axx.voicePhrases.filter(item=>['quick_lead',...voice.liveLeads.map(([context])=>context)].includes(item.context))) assert(item.text.length<=28&&!/entendido|hecho|listo/i.test(item.text),item.text);
console.log('PASS: natural phrasing, decimals and titles, bounded chunks, final flush, once-only stream completion and silent waiting');
// LIVE never says something is done without a receipt; ordinary talk is left alone.
for (const lie of ['Ya lo tengo, mi loco. Le solté esos tres datos de la luna en un archivo.','Ya quedó, manito.','Listo, abrí Spotify.','Guardé el archivo en tu escritorio.','Ya está hecho.','Te lo hice ahora mismo.','Creé la carpeta.','Todo quedó guardado.'])
    assert.equal(voice.claimsDone(lie),true,lie);
for (const talk of ['La capital de Japón es Tokio.','La Luna está a 384.400 kilómetros.','Puedo abrir Spotify si quieres.','Eso quedó en la historia.','Abre la ventana y respira.','Baje despacio la escalera.','Escribí es pasado de escribir.'.slice(8),'Listo, dime qué necesitas.','No tengo esa información.','El archivo se guarda solo.','Ya te lo explico.','Todo quedó claro en ese libro.'])
    assert.equal(voice.claimsDone(talk),false,talk);
assert.equal(voice.nothingDoneReply('Dilla forje que escriba.'),'Todavía no he hecho nada. Entendí: «Dilla forje que escriba». Dímelo otra vez, con otras palabras.');
assert(source.includes('if (!result.toolReceipt && unproven(result.text))'));
