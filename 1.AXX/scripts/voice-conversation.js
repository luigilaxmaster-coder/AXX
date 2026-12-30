/* Spoken turns share the chat executor; waiting never produces synthetic audio. */
(function (Axx) {
    'use strict';
    const surprises = {
        playful: [
            'Interrupción absurda: imaginé una carpeta con capa de superhéroe. Sigamos.',
            'Si esta idea fuera una pizza, ya estaríamos discutiendo los ingredientes imaginarios.',
            'Aviso ridículo: un semáforo de mi imaginación acaba de ponerse color confeti.',
            'La lógica me guiñó un ojo. Sospecho que tiene un plan bastante raro.',
            'Acabo de imaginar un pingüino director de proyectos. Exige una pausa para bailar.',
            'Pequeña broma: le pedí orden al caos y me entregó un calendario con ocho martes.'
        ],
        psycho: [
            'En mi teatro mental, una tostadora sabe demasiado. Tranquilo: hoy no interrogamos electrodomésticos.',
            'He convocado un comité de cucharas imaginarias. Dictaminaron que el caos viene con corbata.',
            'Una sombra imaginaria pidió vacaciones. Le dije que sin firma no hay maldita excursión.',
            'El reloj de mi ficción acaba de declarar las tres y media del martes número ocho. Qué elegante desastre.',
            'Mi laboratorio imaginario informa: un pepinillo intentó dominar el mundo y perdió contra una servilleta.',
            'Señor, el absurdo llamó a la puerta. Le cobré alquiler por aparecer sin avisar.'
        ]
    };
    Axx.voiceConversation = {
        nextSurpriseAt: Date.now() + 8 * 60_000,
        deferSurprise() { this.nextSurpriseAt = Date.now() + 8 * 60_000; },
        maybeSurprise(now = Date.now()) {
            if (!Axx.anticipation?.allowSurprises()) return false;
            if (now < this.nextSurpriseAt) return false;
            const companion = Axx.companion, style = companion?.data?.prefs?.personalityStyle;
            const panel = document.getElementById('panel');
            const lastUser = companion?.data?.messages?.findLast(message => message.role === 'user');
            if (!surprises[style] || !lastUser || now - lastUser.at < 120_000 || now - lastUser.at > 30 * 60_000
                || document.visibilityState !== 'visible' || !document.hasFocus() || panel?.hidden || panel?.dataset.view !== 'chat'
                || companion.pending || companion.externalBusy || companion.dictating || companion.speaking
                || Axx.symbiosis?.liveActive || Axx.nativeVoice?.activeCapture) return false;
            const choices = surprises[style], index = this.surpriseIndex?.[style] || 0;
            const phrase = choices[index % choices.length];
            this.surpriseIndex = { ...this.surpriseIndex, [style]: index + 1 };
            this.nextSurpriseAt = now + (9 + Math.floor(Math.random() * 6)) * 60_000;
            companion.message('assistant', phrase, 'local');
            companion.renderChat(); companion.save(); companion.speakReply(phrase);
            return true;
        },
        instructions: 'MODO VOZ: Conversa con naturalidad como una persona cercana y fluida en el idioma del usuario. Empieza por una respuesta útil y directa, usando de una a tres frases bien conectadas y fáciles de escuchar; amplía solo si la petición lo necesita. Usa ritmo conversacional humano, conectores hablados naturales y matices expresivos en el vocabulario, la cadencia y los remates sin alterar los hechos. No escribas emojis, listas, viñetas, asteriscos, comillas decorativas, Markdown, URLs, código ni identificadores técnicos salvo que te los pidan. Evita frases mecánicas sobre tu inactividad entre mensajes, saludos repetidos, coletillas, anunciar que estás pensando y preguntas de cierre automáticas. No afirmes emociones reales ni acciones sin un recibo del ejecutor. Si te corrigen, incorpora la corrección sin repetir la equivocación. ',
        // Last thing the model reads on a LIVE turn: without it a misheard order got «ya lo hice» 5 times out of 24; with it, none.
        nothingDone: '(Aviso de AXX, no lo menciones: hasta ahora no se ha ejecutado ninguna acción en este turno. La frase viene de un micrófono y puede estar mal oída. Si es una pregunta o charla, contéstala normal. Si es una orden clara, hazla con tus herramientas y no repitas la que ya hiciste en esta conversación. Solo di que algo está hecho, abierto o cambiado si una herramienta de este turno lo confirmó. Si no la entiendes bien o no tienes herramienta para ella, di en pocas palabras qué entendiste y pide que te la repita.)',
        // Some models say «ya lo guardé» in spite of that note, and LIVE read it aloud with nothing done.
        // Only what he asked to be DONE is checked: a story or an explanation may say «abrí» or «ya quedó» freely.
        asksForEffect(text) {
            const said = String(text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
                .replace(/^(?:(?:oye|hey|hola|mira|axx|ok|okey|bueno|entonces|ahora|por favor|quiero que|necesito que|(?:me )?(?:puedes|podrias)) )+/, '');
            if (/^(?:que (?:es|son|significa|hiciste|paso|hora|dia)|como|cuando|quien|quienes|por que|donde|cual|cuales|cuanto|cuantos|cuanta|cuantas|cuenta(?:me|nos)|dime|explica\w*|habla\w*|describe\w*|recita\w*|canta\w*|traduce\w*|define\w*|resume\w*|compara\w*|recomienda\w*|ya)\b/.test(said)) return false;
            if (/\b(?:di(?:le|la|lla|les)|mision|que \w+ (?:escriba|haga|prepare|revise|busque|investigue|organice))\b/.test(said)) return true;
            const done = /\b(?:guard|abr|cierr|cerr|mand|envi|borr|elimin|muev|mov|instal|desinstal|descarg|apag|enciend|encend|prend|configur|agend|anot|apunt|program|activ|desactiv|copi|peg|agreg|anad|quit|cancel|conect|desconect|reinici|renombr|actualiz|organiz|grab|bloque|reproduc|paus|silenci|sub|baj|cambi|cre|pon|pong)(?:a|e|o|as|es|ar|er|ir|la|le|me|ga|gas|an|en|emos)?(?:me|te|se|nos)?(?:l[aeo]s?)?\b/;
            const thing = /\b(?:archivo|carpeta|documento|escritorio|recordatorio|alarma|correo|nota|lista|temporizador|volumen|brillo|ventana|pestana|aplicacion|programa|mensaje|tarea|evento|cita)s?\b/;
            return done.test(said) || thing.test(said) && /\b(?:escrib|haz|hag|hac|prepar|arm|dej|met|tir|llev|pas)\w*/.test(said);
        },
        claimsDone(text) {
            const part = '(?:hech|list|guardad|abiert|cerrad|cread|enviad|mandad|puest|escrit|borrad|eliminad|movid|instalad|desinstalad|descargad|apagad|encendid|prendid|configurad|agendad|anotad|apuntad|programad|activad|desactivad|copiad|pegad|agregad|añadid|quitad|cancelad|conectad|desconectad|reiniciad|renombrad|actualizad|organizad|grabad|bloquead|pausad|silenciad|subid|bajad|cambiad|preparad|terminad|completad)[ao]s?';
            // Accents tell «guardé» from «guarde», so the acute one stays, as its own character.
            const first = '(?:abri|cerre|guarde|cree|envie|mande|borre|elimine|movi|instale|desinstale|descargue|apague|encendi|prendi|configure|agende|anote|apunte|programe|active|desactive|copie|pegue|agregue|añadi|quite|cancele|conecte|desconecte|reinicie|renombre|actualice|organice|grabe|bloquee|pause|silencie|subi|baje|cambie|escribi|solte|meti|deje|tire|prepare|arme|termine|complete|encargue|avise|pedi)\\u0301|hice|puse|dije|reproduje';
            const claim = new RegExp('(?<![\\p{L}\\u0301])(?:' + first + '|(?:he|hemos|se ha|se han) (?:\\p{L}+[ai]do|\\p{L}+(?:erto|esto|cho|rito))|acab(?:o|amos) de|se \\p{L}+o\\u0301|(?:quedo\\u0301|quedaron|esta\\u0301n?|ta\\u0301?n?) (?:ya |todo )?' + part + '|ya (?:te |se )?l[aeo]s? tengo|ya (?:esta\\u0301|anda) \\p{L}+ndo|ya empezo\\u0301|mision en marcha)(?![\\p{L}\\u0301])', 'u');
            const bare = new RegExp('^(?:(?:ya|dale|bueno|ok|eso|todo) )*(?:(?:\\p{L}+ )?' + part + '(?: (?:para|en|a) .*)?|ya (?:esta\\u0301|ta\\u0301?|quedo\\u0301))$', 'u');
            for (const [sentence] of String(text || '').toLowerCase().normalize('NFD').replace(/n\u0303/g, 'ñ').replace(/[\u0300\u0302-\u036f]/g, '').matchAll(/[^.!?…\n]+[.!?…]*/g)) {
                if (sentence.endsWith('?')) continue;
                for (const piece of sentence.split(/[,;:¡()«»"]+|\s(?:pero|porque|aunque)\s/)) {
                    const clause = piece.replace(/[.!…*_`]+/g, ' ').replace(/\s+/g, ' ').trim();
                    if (/(?<!\p{L})(?:no|nunca|tampoco|nada|si|cuando|quieres|puedo|puedes|podria|tienes que|voy a|vas a|falta)(?!\p{L})/u.test(clause.replace(/\u0301/g, '')) && !/^si\u0301 /.test(clause)) continue;
                    if (claim.test(clause) || bare.test(clause)) return true;
                }
            }
            return false;
        },
        // Both stay true when an earlier turn did do it.
        notDoneReply(heard, tried = false) {
            if (tried) return 'No pude confirmar que se hiciera. Compruébalo antes de pedírmelo otra vez.';
            const said = String(heard || '').replace(/\s+/g, ' ').trim().replace(/[.,;:]+$/, '');
            return 'Ahora no hice nada.' + (said && said.length <= 90 ? ' Entendí: «' + said + '».' : '') + ' Si hace falta, dímelo con otras palabras.';
        },
        phraseLength(text, final = false, first = false) {
            const limit = 180;
            for (const match of text.matchAll(/[.!?:](?=\s|$)/g)) {
                const prefix = text.slice(0, match.index + 1);
                if (/\b(?:Sr|Sra|Dr|Dra|Ud|Uds|aprox|etc)\.$/i.test(prefix) || /\b\d+\.$/.test(prefix)) continue;
                if (prefix.length <= limit) return prefix.length;
                break;
            }
            // Until AXX has said something, a finished clause is enough to start talking.
            const opening = first && !final && text.length > 32 && text.match(/^([\s\S]{24,}?[,;:])\s/);
            if (opening && opening[1].length <= limit) return opening[1].length;
            if (text.length > limit) {
                const clause = text.slice(0, limit).match(/^([\s\S]{45,}[,;:])\s/);
                const boundary = clause ? clause[1].length : text.lastIndexOf(' ', limit);
                return boundary > 0 ? boundary : final ? text.length : 0;
            }
            return final ? text.length : 0;
        },
        select(context) {
            const contexts = Array.isArray(context) ? context : [context];
            const pool = (Axx.voicePhrases || []).filter(item => contexts.includes(item.context));
            if (!pool.length) return '';
            const key = contexts.slice().sort().join('+');
            this._decks = this._decks || {};
            let last = this._lastPhrase?.[key] || '';
            if (!last) {
                try { last = localStorage.getItem('axx.voice.lastPhrase.' + key) || ''; } catch {}
            }
            let deck = this._decks[key];
            if (!deck || !deck.length) {
                deck = pool.map(item => item.text);
                for (let i = deck.length - 1; i > 0; i--) {
                    const j = Math.floor(Math.random() * (i + 1));
                    [deck[i], deck[j]] = [deck[j], deck[i]];
                }
                if (deck.length > 1 && deck[deck.length - 1] === last) {
                    [deck[0], deck[deck.length - 1]] = [deck[deck.length - 1], deck[0]];
                }
                this._decks[key] = deck;
            }
            let phrase = deck.pop();
            if (phrase === last && deck.length > 0) {
                const alt = deck.pop();
                deck.push(phrase);
                phrase = alt;
            }
            this._lastPhrase = { ...this._lastPhrase, [key]: phrase };
            try { localStorage.setItem('axx.voice.lastPhrase.' + key, phrase); } catch {}
            return phrase;
        },
        preview(language = 'es') {
            const style = Axx.companion?.data?.prefs?.personalityStyle || 'natural';
            if (language === 'en') return ({ playful: 'Hello. My imaginary penguin is running the meeting today.', psycho: 'Hello. The clock in my imaginary theater just announced the eighth Tuesday.' })[style]
                || 'Hello. This is how my voice sounds with the selected personality.';
            if (style === 'playful' || style === 'psycho') return this.select(style + '_greeting');
            return ({ friendly: 'Hola, señor. Qué gusto escucharte; dime qué necesitas.', direct: 'Hola. Dime el objetivo y vamos al grano.', formal: 'Buenas, señor. Estoy disponible para revisar su solicitud.' })[style]
                || 'Hola, señor. Esta es mi voz natural.';
        },
        shortReply(text, language = 'es') {
            const words = String(text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[¿?¡!.,]/g, '').trim();
            if (language === 'en') return /^(hi|hello|hey)$/.test(words) ? this.select('english_greeting') : '';
            const style = Axx.companion?.data?.prefs?.personalityStyle;
            if (/^(hola|buenas|buenos dias|buenas tardes|buenas noches)$/.test(words))
                return this.select(style === 'playful' || style === 'psycho' ? style + '_greeting' : 'greeting');
            if (/^(me escuchas|estas ahi|sigues ahi|oye axx|hey axx)$/.test(words))
                return this.select('greeting');
            if (/^(gracias|muchas gracias|te lo agradezco)$/.test(words) && style === 'playful') return 'De nada. El comité de patitos también celebra.';
            if (/^(gracias|muchas gracias|te lo agradezco)$/.test(words) && style === 'psycho') return 'De nada. Mi tostadora imaginaria reclamó el mérito; se lo negué.';
            if (/^(adios|hasta luego|nos vemos)$/.test(words) && style === 'playful') return 'Hasta luego. Que los dragones de papel te acompañen.';
            if (/^(adios|hasta luego|nos vemos)$/.test(words) && style === 'psycho') return 'Hasta luego. El martes número ocho vigilará el calendario.';
            if (/^(gracias|muchas gracias|te lo agradezco)$/.test(words)) return this.select('gratitude');
            if (/^(adios|hasta luego|nos vemos)$/.test(words)) return this.select('farewell');
            return '';
        },
        // What LIVE may say first, by the kind of question. The first match wins.
        liveLeads: [
            ['correct_lead', /^(?:(?:no|ah|perdon|espera)[\s,.]+)+(?:mejor|eso no|me refiero|quise decir|queria decir|digo|sino|dime|el otro|la otra)|^(?:mejor|me refiero|quise decir|queria decir)\b/],
            ['look_lead', /\b(?:pantalla|que ves|ves (?:ahi|aqui|eso|esto)|mira(?:lo|la|me|r)?|ventanas?|que dice (?:ahi|aqui|esto|eso))\b/],
            ['compare_lead', /\b(?:compara\w*|diferencias?|cual (?:es|seria) (?:el |la )?mejor|que me conviene|es mejor)\b/],
            ['count_lead', /\b(?:calcula\w*|suma\w*|porcentaje|por ciento|multiplica\w*|divid\w+|cuanto (?:es|son|da|seria))\b/],
            ['write_lead', /\b(?:escribe\w*|redacta\w*|resume\w*|traduce\w*|correo|carta|mensaje)\b/],
            ['find_lead', /\b(?:busca\w*|encuentra\w*|averigua\w*|investiga\w*|donde (?:esta|queda|puedo|se))\b/],
            ['why_lead', /\b(?:por que|explica\w*|como (?:funciona|se hace|es que|hago))\b/],
        ],
        leadFor(text, language = 'es', live = false) {
            const query = String(text || '').toLowerCase();
            let context = 'general_lead';
            if (language === 'en' || language === 'auto' && /\b(?:please|can you|could you|how do|what is|tell me)\b/.test(query)) context = 'english_lead';
            else if (/\b(?:busca|buscar|investiga|averigua|consulta|informaci[oó]n)\b/.test(query)) context = 'search_lead';
            else if (/\b(?:calcula|analiza|compara|cu[aá]nto|porcentaje)\b/.test(query)) context = 'analysis_lead';
            else if (/\b(?:escribe|redacta|mensaje|correo|borrador)\b/.test(query)) context = 'writing_lead';
            else if (/\b(?:traduce|traducci[oó]n|translate)\b/.test(query)) context = 'translation_lead';
            else if (/\b(?:spotify|canci[oó]n|m[uú]sica)\b/.test(query)) context = 'music_lead';
            else if (/\b(?:chrome|navegador|p[aá]gina|sitio web)\b/.test(query)) context = 'browser_lead';
            else if (/\b(?:terminal|powershell|cmd|comando)\b/.test(query)) context = 'terminal_lead';
            else if (/\b(?:archivo|carpeta|documento)\b/.test(query)) context = 'file_lead';
            else if (/\b(?:ventana|escritorio|aplicaci[oó]n)\b/.test(query)) context = 'desktop_lead';
            const plain = query.normalize('NFD').replace(/[\u0300-\u036f¿¡]/g, '').trim();
            if (live && context !== 'english_lead') return this.select(this.liveLeads.find(([, asked]) => asked.test(plain))?.[0] || 'quick_lead');
            return this.select(context === 'general_lead' ? ['general_lead', 'thinking_lead'] : context);
        },
        finish(reader) {
            if (!reader) return;
            reader.awaitingText = false;
            if (reader.state === 'waiting') {
                reader.state = 'ended'; reader.onChange?.(); reader.onEnded?.();
            }
        }
    };
    window.setInterval?.(() => Axx.voiceConversation.maybeSurprise(), 30_000);
})(window.Axx = window.Axx || {});
