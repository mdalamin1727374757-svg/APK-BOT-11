# AI App Builder Telegram Bot

## APK (GitHub লাগে না)
আইডিয়া, .html বা web প্রজেক্টের ZIP থেকে বট নিজেই signed APK বানায়। Native Android (Gradle) source-এর
জন্যই শুধু GitHub builder লাগে। ফ্রি AI key-তে চাপ কমাতে 20-role টিম বন্ধ থাকে; চালু করতে AGENT_TEAM=1।
BOT_TOKEN বদলালে (MASTER_KEY না থাকলে) নতুন APK পুরোনোটির উপরে ইনস্টল হবে না।

## সবচেয়ে সহজ: Render > New > Blueprint (শুধু BOT_TOKEN ও OWNER_ID চাইবে)

## অথবা হাতে Web Service
Build Command: `pip install -r requirements.txt`
Start Command: `python main.py`

Environment Variables: `BOT_TOKEN`, `OWNER_ID`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`
(AI key অন্তত একটি)।

APK বানাতে আরও লাগবে: `GITHUB_TOKEN`, `BUILD_REPO` (username/apk-builds), তারপর বটে একবার
`/buildrepo username/apk-builds`।

ফ্রি প্ল্যানে কিছুক্ষণ ব্যবহার না হলে বট ঘুমিয়ে পড়ে (Render URL খুললে জাগে), এবং restart বা
redeploy হলে user, সীমা, project, backup ও বটে বসানো key মুছে যায়। স্থায়ী রাখতে paid plan ও disk
(Background Worker) ব্যবহার করুন।

## খরচ
Background worker (starter) ও 1 GB persistent disk: মাসে প্রায় $7.25। চলতি দাম render.com/pricing-এ দেখে নিন।

## চালানোর ধাপ
1. Telegram-এ @BotFather থেকে bot token নিন, @userinfobot থেকে আপনার numeric ID নিন।
2. ZIP extract করুন। GitHub-এ Private repository বানিয়ে Add file > Upload files দিয়ে সব ফাইল
   repository-র মূল জায়গায় (কোনো ফোল্ডারের ভেতরে নয়) আপলোড করুন।
3. Render > New > Blueprint > repository বাছুন।
4. BOT_TOKEN, OWNER_ID এবং GEMINI_API_KEY, GROQ_API_KEY, OPENAI_API_KEY-এর যেগুলো আছে দিন, তারপর Apply।
   বট আগে Gemini, ব্যর্থ হলে Groq, তারপর OpenAI ব্যবহার করে।
   মডেল বদলাতে GEMINI_MODEL, GROQ_MODEL বা OPENAI_MODEL environment variable যোগ করুন।
5. Deploy শেষে Environment থেকে MASTER_KEY কপি করে নিরাপদে রাখুন। এটি হারালে backup খোলা যাবে না।
6. Telegram-এ বটে /start পাঠান।

API key বা token কখনো GitHub-এ আপলোড করবেন না।

## APK চালু করা (একবার)
1. GitHub-এ আরেকটি **Private** repository বানান (যেমন apk-builds), "Add a README" টিক দিন।
2. GitHub > Settings > Developer settings > Fine-grained tokens: শুধু ওই repository বাছুন এবং
   Contents, Actions, Workflows তিনটিতে Read and write দিন।
3. বটে: Owner Panel > API Keys > GitHub-এ token বসান।
4. বটে লিখুন: /buildrepo আপনার-username/apk-builds

APK debug signed, Play Store-এর জন্য নয়। নতুন version ইনস্টলের আগে পুরোনোটি uninstall করতে হতে পারে।
আইডিয়া বা অন্য কোড থেকে বানানো অ্যাপ WebView অ্যাপ। GitHub Actions-এর ফ্রি মিনিটের সীমা আছে।
Project ফাইল disk-এ থাকে, encrypted backup-এর মধ্যে নয়।

## Token ও User সীমা
Owner Panel > Token ও User সীমা। এছাড়া /users, /quota ID token, /dailyall token, /deluser ID।

## বড় অ্যাপ
অ্যাপ ফাইল ধরে ধরে লেখা হয়। সীমা থাকে AI token ও খরচ, ফাইল সীমা, Telegram (নামানো 20 MB, পাঠানো 50 MB)
এবং build সময় (60 মিনিট)। আপডেটের পরে বটে আবার /buildrepo চালান।

## API key বসানো
/start > Owner Panel > API Keys। বটে বসানো key, Render-এর key-এর চেয়ে অগ্রাধিকার পায়।

## আছে
/start ও মেনু, token limit ও daily quota, permission, admin, 2-step confirm, audit log, ZIP যাচাই ও
secret scan, 20-role পরিকল্পনা, AI chat, গ্রুপ status, encrypted 90-দিন backup, pin, restore।

## আরও আছে
/stats, মাসিক সীমা (সীমা মেনুতে), /addbutton নাম | লেখা-বা-লিংক, /delbutton, /movebutton,
/export, /import, /reset, /cancel, backup ব্যর্থ হলে owner-কে alert।

Off-site backup (ঐচ্ছিক): Render-এ S3_BUCKET, S3_ENDPOINT, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
AWS_DEFAULT_REGION (R2 হলে auto) দিন। S3-তে 90 দিনের মোছা bucket lifecycle rule দিয়ে করুন; pinned ফাইলও
ওই rule-এ মুছবে।

## আরও কমান্ড
AI App Builder-এ template, /mykey, /lang bn|en|auto, গ্রুপে /ask ও /chatai, /publish (APK-তে reply),
/keystore (release signing), /fork, /diff, /bug। বাড়তি সীমা: Owner Panel > Token ও User সীমা।
Build-এ ClamAV malware scan ও dependency তালিকা হয়। Keystore সব অ্যাপের জন্য একটিই, তাই
APK বানানোর অনুমতি শুধু বিশ্বস্ত লোককে দিন। আপডেটের পরে আবার /buildrepo চালান।

## এখনো নেই বা আংশিক
Voice/Audio template, স্বয়ংক্রিয় crash report (এখন /bug), পুরো মেনুর ইংরেজি অনুবাদ,
Owner VIP priority queue, একসাথে একাধিক build, group সদস্য নিয়ন্ত্রণ ও আলাদা demo mode,
পূর্ণ CycloneDX/SPDX SBOM ও dependency lock।


সবাই APK বানাতে পারে। বন্ধ করতে /kill apk on। দৈনিক token 0 দিলে সীমা থাকে না।
