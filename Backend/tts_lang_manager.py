# Copyright 2026 Reksmei Arkadiusz-Davidavic
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Localized welcome, pre-attempt target callout, and outro templates across 13 languages."""

# Welcome Messages
swedish_welcome_messages = [
    "Hej {player_name}, välkommen till AI straffutmaningen. Låt oss komma igång!", 
    "Välkommen till AI straffutmaningen {player_name}, dags att visa dina färdigheter!", 
    "Visa oss vad du går för {player_name}!",
    "Det är dags nu {player_name}! Visa oss dina fotbollskunskaper!"
]

norwegian_welcome_messages = [
        "Hei {player_name}, velkommen til AI straffeutfordringen. La oss komme i gang!", 
        "Velkommen til AI straffeutfordringen {player_name}, på tide å vise dine ferdigheter!", 
        "Vis oss hva du går for {player_name}!",
        "Det er på tide nå {player_name}! Vis oss dine fotballferdigheter!"
]

danish_welcome_messages = [
    "Hej {player_name}, velkommen til AI straffesparksudfordringen. Lad os komme i gang!", 
    "Velkommen til AI straffesparksudfordringen {player_name}, på tide at vise dine færdigheder!", 
    "Vis os hvad du går for {player_name}!",
    "Det er på tide nu {player_name}! Vis os dine fodboldfærdigheder!"
]

polish_welcome_messages = [
    "Cześć {player_name}, witaj w wyzwaniu rzutów karnych AI. Zaczynajmy!",
    "Witaj w wyzwaniu rzutów karnych AI {player_name}, czas pokazać swoje umiejętności!",
    "Pokaż na co cię stać {player_name}!",
    "Czas start {player_name}! Pokaż swoje umiejętności piłkarskie!"
]

german_welcome_messages = [
    "Hallo {player_name}, willkommen zur AI Penalty Challenge. Fangen wir an!",
    "Willkommen zur AI Penalty Challenge {player_name}, Zeit deine Fähigkeiten zu zeigen!",
    "Zeig uns was du drauf hast {player_name}!",
    "Es geht los {player_name}! Zeig uns deine Fußball-Fähigkeiten!"
]

spanish_welcome_messages = [
    "Hola {player_name}, bienvenido al desafío de penaltis de IA. ¡Empecemos!",
    "Bienvenido al desafío de penaltis de IA {player_name}, ¡hora de mostrar tus habilidades!",
    "Demuestra lo que tienes {player_name}!",
    "¡Es hora {player_name}! ¡Demuestra tus habilidades futbolísticas!"
]

french_welcome_messages = [
    "Salut {player_name}, bienvenue au défi du penalty IA. C'est parti !",
    "Bienvenue au défi du penalty IA {player_name}, il est temps de nous montrer ce que tu sais faire !",
    "Montre-nous ce que tu as dans le ventre {player_name} !",
    "C'est l'heure {player_name} ! Montre-nous tes talents de tireur de penalty !"
]

english_welcome_messages = [
    "Hi {player_name}, welcome to the AI Penalty Challenge. Let's get started!", 
    "Welcome to the AI Penalty Challenge {player_name}, time to show us your skills!", 
    "Show us what you've got {player_name}!",
    "It's go time {player_name}! Show us your penalty kick skills!"
]

arabic_welcome_messages = [
    "مرحبًا {player_name}، أهلاً بك في تحدي ركلات الترجيح بالذكاء الاصطناعي. هيا لنبدأ!",
    "أهلاً بك في تحدي ركلات الترجيح بالذكاء الاصطناعي يا {player_name}، حان الوقت لتُظهر لنا مهاراتك!",
    "أرِنا ما لديك يا {player_name}!",
    "حان وقت الانطلاق يا {player_name}! أظهر لنا مهاراتك في تسديد ركلات الجزاء!"
]

ukrainian_welcome_messages = [
    "Привіт, {player_name}, ласкаво просимо до AI Penalty Challenge. Починаймо!",
    "Ласкаво просимо до AI Penalty Challenge, {player_name}, час показати свою майстерність!",
    "Покажи нам, на що ти здатен, {player_name}!",
    "Час настав, {player_name}! Покажи свою майстерність у виконанні пенальті!"
]

italian_welcome_messages = [
    "Ciao {player_name}, benvenuto alla AI Penalty Challenge. Iniziamo!",
    "Benvenuto alla AI Penalty Challenge {player_name}, è il momento di mostrare le tue abilità!",
    "Facci vedere cosa sai fare, {player_name}!",
    "Si parte, {player_name}! Mostraci le tue abilità ai calci di rigore!"
]

japanese_welcome_messages = [
    "こんにちは、{player_name}さん、AIペナルティチャレンジへようこそ。さあ、始めましょう！",
    "AIペナルティチャレンジへようこそ、{player_name}さん！あなたのスキルを見せる時です！",
    "実力を見せてください、{player_name}さん！",
    "さあ本番です、{player_name}さん！ペナルティキックの腕前を見せてください！"
]

portuguese_welcome_messages = [
    "Olá {player_name}, bem-vindo ao Desafio de Pênaltis de IA. Vamos começar!",
    "Bem-vindo ao Desafio de Pênaltis de IA, {player_name}, hora de mostrar suas habilidades!",
    "Mostre o que você sabe fazer, {player_name}!",
    "É hora do show, {player_name}! Mostre suas habilidades nas cobranças de pênalti!"
]

# Pre-attempt messages
swedish_pre_attempt_messages = [
    "Okej {player_name}, för försök {attempt_no}, sikta på den {target} sidan av målet. Lycka till!", 
    "Redo {player_name}? Sikta på den {target} sidan av målet. Nu kör vi!", 
    "Nu kör vi {player_name}! På försök {attempt_no}, sikta på den {target} sidan av målet. Du fixar det!",
    "På försök {attempt_no}, kommer du att sikta på {target}. Lycka till!"
]

norwegian_pre_attempt_messages = [
            "Okay {player_name}, for forsøk {attempt_no}, sikt på den {target} siden av målet. Lykke til!", 
            "Klar {player_name}? Sikt på den {target} siden av målet. Nå kjører vi!", 
            "Nå er det dags {player_name}! På forsøk {attempt_no}, sikt på den {target} siden av målet. Du klarer det!",
            "På forsøk {attempt_no}, skal du sikte på {target}. Lykke til!"
        ]

danish_pre_attempt_messages = [
    "Okay {player_name}, for forsøg {attempt_no}, sigt efter den {target} side af målet. Held og lykke!", 
    "Klar {player_name}? Sigt efter den {target} side af målet. Nu kører vi!", 
    "Nu er det tid {player_name}! På forsøg {attempt_no}, sigt efter den {target} side af målet. Du klarer det!",
    "På forsøg {attempt_no}, vil du sigte efter {target}. Held og lykke!"
]


polish_pre_attempt_messages = [
    "Okej {player_name}, przy próbie {attempt_no}, celuj w {target} część bramki. Powodzenia!",
    "Gotowy {player_name}? Celuj w {target} część bramki. Do dzieła!",
    "Czas na strzał {player_name}! Przy próbie {attempt_no}, celuj w {target} część bramki. Dasz radę!",
    "Przy próbie {attempt_no}, będziesz celować w {target} część bramki. Powodzenia!"
]


german_pre_attempt_messages = [
    "Okay {player_name}, für Versuch {attempt_no}, ziele auf die Ecke {target} des Tors. Viel Glück!",
    "Bereit {player_name}? Ziele auf die Ecke {target} des Tors. Packen wir es an!",
    "Los geht's {player_name}! Bei Versuch {attempt_no}, ziele auf die Ecke {target} des Tors. Du schaffst das!",
    "Bei Versuch {attempt_no}, zielst du auf {target}. Viel Erfolg!"
]

spanish_pre_attempt_messages = [
    "Bien {player_name}, para el intento {attempt_no}, apunta al lado {target} de la portería. ¡Buena suerte!",
    "¿Listo {player_name}? Apunta al lado {target} de la portería. ¡Vamos a hacerlo!",
    "¡Es hora {player_name}! En el intento {attempt_no}, apunta al lado {target} de la portería. ¡Tú puedes!",
    "En el intento {attempt_no}, estarás apuntando {target}. ¡Mucha suerte!"
]

french_pre_attempt_messages = [
    "Allez {player_name}, pour l'essai {attempt_no}, vise le côté {target} du filet. Bonne chance !",
    "Prêt {player_name} ? Vise le côté {target} du filet. C'est parti !",
    "C'est l'heure {player_name} ! Pour l'essai {attempt_no}, vise le côté {target} du filet. Tu peux le faire !",
    "Pour l'essai {attempt_no}, tu vas viser le {target}. Bonne chance !"
]

english_pre_attempt_messages = [
    "Okay {player_name}, for attempt {attempt_no}, aim for the {target} side of the net. Good luck!", 
    "Ready {player_name}? Aim for the {target} side of the net. Let's do this!", 
    "Go time {player_name}! On attempt {attempt_no}, aim for the {target} side of the net. You got this!",
    "On attempt {attempt_no}, you'll be aiming for the {target}. Best of luck!"
]

arabic_pre_attempt_messages = [
    "حسنًا يا {player_name}، في المحاولة رقم {attempt_no}، صوّب نحو الركن {target} من المرمى. حظًا موفقًا!",
    "هل أنت مستعد يا {player_name}؟ صوّب نحو الركن {target} من المرمى. هيا بنا!",
    "حان وقت التسديد يا {player_name}! في المحاولة رقم {attempt_no}، صوّب نحو الركن {target} من المرمى. يمكنك فعلها!",
    "في المحاولة رقم {attempt_no}، ستصوّب نحو الركن {target}. كل التوفيق لك!"
]

ukrainian_pre_attempt_messages = [
    "Гаразд, {player_name}, для спроби {attempt_no} цілься у {target} кут воріт. Хай щастить!",
    "Готовий, {player_name}? Цілься у {target} кут воріт. Погнали!",
    "Твій вихід, {player_name}! У спробі {attempt_no} цілься у {target} кут воріт. У тебе вийде!",
    "У спробі {attempt_no} ти цілитимешся у {target} кут. Бажаю успіху!"
]

italian_pre_attempt_messages = [
    "Bene {player_name}, per il tentativo {attempt_no}, mira {target} nella porta. Buona fortuna!",
    "Pronto {player_name}? Mira {target} nella porta. Facciamolo!",
    "È il momento {player_name}! Nel tentativo {attempt_no}, mira {target} nella porta. Ce la puoi fare!",
    "Nel tentativo {attempt_no}, mirerai {target}. In bocca al lupo!"
]

japanese_pre_attempt_messages = [
    "よし、{player_name}さん、{attempt_no}回目のキックはゴールの{target}を狙いましょう。頑張ってください！",
    "準備はいいですか、{player_name}さん？ゴールの{target}を狙って。さあ行きましょう！",
    "本番ですよ、{player_name}さん！{attempt_no}回目はゴールの{target}を狙いましょう。あなたならできます！",
    "{attempt_no}回目はゴールの{target}を狙います。健闘を祈ります！"
]

portuguese_pre_attempt_messages = [
    "Certo {player_name}, na tentativa {attempt_no}, mire no {target} do gol. Boa sorte!",
    "Pronto, {player_name}? Mire no {target} do gol. Vamos nessa!",
    "É agora, {player_name}! Na tentativa {attempt_no}, mire no {target} do gol. Você consegue!",
    "Na tentativa {attempt_no}, você vai mirar no {target}. Boa sorte!"
]

# Outro messages
swedish_outro_messages = [
    "Bra jobbat {player_name}, gå och prata med en tränare för att höra din analys!",
    "Tack för att du var med {player_name}, gå och prata med en tränare för att höra din analys!",
    "Snyggt jobbat {player_name}, gå och prata med en tränare för att höra din analys!"
]

danish_outro_messages = [
    "Godt gået {player_name}, gå hen og snak med en træner for at høre din analyse!",
    "Tak fordi du deltog {player_name}, gå hen og snak med en træner for at høre din analyse!",
    "Godt arbete {player_name}, gå hen og snak med en træner for at høre din analyse!"
]
       
norwegian_outro_messages = [
    "Bra jobba {player_name}, gå og snakk med en trener for å høre din analyse!",
    "Takk for at du deltok {player_name}, gå og snakk med en trener for å høre din analyse!",
    "Bra jobba {player_name}, gå og snakk med en trener for å høre din analyse!"
]

polish_outro_messages = [
    "Dobra robota {player_name}, idź do trenera, aby usłyszeć swoją analizę!",
    "Dzięki za udział {player_name}, idź do trenera, aby usłyszeć swoją analizę!",
    "Świetna robota {player_name}, idź do trenera, aby usłyszeć swoją analizę!"
]

german_outro_messages = [
    "Gute Arbeit {player_name}, geh zu einem Trainer, um deine Analyse zu hören!",
    "Danke fürs Mitmachen {player_name}, geh zu einem Trainer, um deine Analyse zu hören!",
    "Toller Job {player_name}, geh zu einem Trainer, um deine Analyse zu hören!"
]

spanish_outro_messages = [
    "¡Buen trabajo {player_name}, ve con un entrenador para escuchar tu análisis!",
    "¡Gracias por participar {player_name}, ve con un entrenador para escuchar tu análisis!",
    "¡Excelente trabajo {player_name}, ve con un entrenador para escuchar tu análisis!"
]

french_outro_messages = [
    "Beau travail {player_name}, va trouver un coach pour entendre ton analyse !",
    "Merci d'avoir participé {player_name}, va trouver un coach pour entendre ton analyse !",
    "Bien joué {player_name}, va trouver un coach pour entendre ton analyse !"
]

english_outro_messages = [
    "Solid effort {player_name}, go find a coach to hear your analysis!",
    "Thanks for taking part {player_name}, go find a coach to hear your analysis!",
    "Nice job {player_name}, go find a coach to hear your analysis!"
]

arabic_outro_messages = [
    "مجهود رائع يا {player_name}، اذهب وابحث عن مدرب لتسمع تحليلك!",
    "شكرًا لمشاركتك يا {player_name}، اذهب وابحث عن مدرب لتسمع تحليلك!",
    "أحسنت يا {player_name}، اذهب وابحث عن مدرب لتسمع تحليلك!"
]

ukrainian_outro_messages = [
    "Чудова спроба, {player_name}, звернися до тренера, щоб почути свій аналіз!",
    "Дякуємо за участь, {player_name}, звернися до тренера, щоб почути свій аналіз!",
    "Гарна робота, {player_name}, звернися до тренера, щоб почути свій аналіз!"
]

italian_outro_messages = [
    "Ottimo impegno {player_name}, vai a cercare un allenatore per ascoltare la tua analisi!",
    "Grazie per aver partecipato {player_name}, vai a cercare un allenatore per ascoltare la tua analisi!",
    "Bel lavoro {player_name}, vai a cercare un allenatore per ascoltare la tua analisi!"
]

japanese_outro_messages = [
    "お疲れさまでした、{player_name}さん！コーチのところへ行って分析を聞いてみましょう！",
    "ご参加ありがとうございます、{player_name}さん！コーチのところへ行って分析を聞いてみましょう！",
    "ナイスプレーです、{player_name}さん！コーチのところへ行って分析を聞いてみましょう！"
]

portuguese_outro_messages = [
    "Belo esforço, {player_name}, vá falar com um treinador para ouvir sua análise!",
    "Obrigado por participar, {player_name}, vá falar com um treinador para ouvir sua análise!",
    "Bom trabalho, {player_name}, vá falar com um treinador para ouvir sua análise!"
]