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
        // Some models say «ya lo guardé» in spite of that note, and LIVE read it aloud with nothing done. Without a tool receipt it is not said.
        claimsDone(text) {
            const said = String(text || '').toLowerCase().normalize('NFD').replace(/n\u0303/g, 'ñ').replace(/[\u0300\u0302-\u036f]/g, '');
            return /(?<![\p{L}\u0301])(?:(?:ya )?(?:te |se )?l[aeo]s? (?:hice|tengo listo|tengo hecho)|ya (?:te )?l[aeo]s? tengo|ya quedo\u0301|(?:ya|todo) (?:quedo\u0301 |esta\u0301 )(?:(?:hech|list|guardad|abiert|cerrad|cread|enviad|puest)[ao]s?)|(?:abri\u0301|cerre\u0301|guarde\u0301|cree\u0301|envie\u0301|mande\u0301|borre\u0301|elimine\u0301|movi\u0301|instale\u0301|descargue\u0301|apague\u0301|encendi\u0301|prendi\u0301|subi\u0301|baje\u0301|configure\u0301|agende\u0301|anote\u0301|programe\u0301|active\u0301|desactive\u0301|copie\u0301|pegue\u0301|reproduje|pause\u0301|escribi\u0301)(?![\p{L}\u0301])|(?:solte\u0301|meti\u0301|deje\u0301|puse|tire\u0301|prepare\u0301|arme\u0301|hice)(?![\p{L}\u0301])[^.!?]{0,60}\b(?:archivo|carpeta|documento|escritorio|nota|recordatorio|alarma|correo))/u.test(said);
        },
        nothingDoneReply(heard) {
            const said = String(heard || '').replace(/\s+/g, ' ').trim().replace(/[.,;:]+$/, '');
            return 'Todavía no he hecho nada.' + (said && said.length <= 90 ? ' Entendí: «' + said + '».' : '') + ' Dímelo otra vez, con otras palabras.';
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
