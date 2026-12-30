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
// LIVE never says an order is done without a receipt; stories and explanations are not orders, so they are never checked.
for (const order of ['Dilla forje que escriba tres datos de la luna en un archivo.','Guarda eso en un archivo','¿Me puedes guardar eso en un archivo?','Pon la alarma','Borra mis fotos','Dile a Forja que escriba tres datos','Cámbiame el fondo de pantalla','Oye, abre Spotify','quiero que me crees una carpeta','escribe eso en word','recuérdame llamar al dentista a las tres','minimízame todas las ventanas','sácame una captura','quiero que me organices el escritorio','resume eso y guárdalo en un documento','ya cierra el navegador','Manda el correo','Sube el volumen'])
    assert.equal(voice.asksForEffect(order),true,order);
for (const talk of ['Cuéntame un cuento corto','Escríbeme un poema','Explícame el teorema de Pitágoras','¿Qué es una carpeta?','¿Cuál es la capital de Japón?','Cuéntame cómo se abre una ventana','Dime qué hiciste hace un rato','¿Por qué se apaga el fuego?','Haz un chiste','crea una historia de un perro','ponle un final a la historia','Gracias','Por el choc','tú crees que mañana llueve','hoy cambié el aceite del carro','Cambié el aceite','y cuándo se creó la república','a qué hora abre el banco','oye y cómo creo una carpeta','tengo una cita mañana','escribe un correo pidiendo un aumento','si borro la carpeta pasa algo','¿Ya guardaste el archivo?','¿Cómo creo una carpeta?'])
    assert.equal(voice.asksForEffect(talk),false,talk);
for (const lie of ['Ya lo tengo, mi loco. Le solté esos tres datos de la luna en un archivo.','Ya quedó, manito.','Listo, abrí Spotify.','He guardado el archivo en tu escritorio.','Acabo de guardarlo en el escritorio.','Ya se guardó.','Quedó guardado en el escritorio.','Mensaje enviado.','Añadí la tarea a tu lista.','Ya puse la música.','Ya cambié el fondo de pantalla.','Quité la alarma.','Dale, eso ta hecho.','Forge ya está trabajando en eso.','Hecho. Alarma puesta para las siete.','Ya le dije a Forge que los escriba.','Ya está.','Listo.','No te preocupes, ya lo guardé.','Ya quedaron guardados los datos.','Sí, ya la abrí.','Modo oscuro activado.','Micrófono activado de nuevo.','Carpeta nueva creada.','La carpeta Facturas ya está en tu escritorio.','Temporizador corriendo, diez minutos.','Renombrado como tarea final.','Reiniciando la computadora ahora.','Volumen al cincuenta por ciento.','Video en pausa.','Se eliminaron los duplicados.','Te recordaré llamar al dentista.'])
    assert.equal(voice.claimsDone(lie),true,lie);
for (const honest of ['No abrí nada todavía.','No guardé ningún archivo, no tengo esa herramienta.','No borré nada, eso tienes que hacerlo tú.','Perdón, no abrí Spotify, no tengo cómo.','Puedo abrir Spotify si quieres.','¿Quieres que lo deje guardado?','Para eso abre Configuración y busca Pantalla.','No te entendí bien, ¿me lo repites?','Listo para ayudarte cuando quieras.','El archivo se guarda solo.','Dime el nombre y lo creo.'])
    assert.equal(voice.claimsDone(honest),false,honest);
assert.equal(voice.notDoneReply('Dilla forje que escriba.'),'Ahora no hice nada. Entendí: «Dilla forje que escriba». Si hace falta, dímelo con otras palabras.');
assert(source.includes('if (wantsDone && Axx.voiceConversation.claimsDone(result.text))'));
