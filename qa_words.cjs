const {chromium}=require('playwright');
const assert=require('node:assert/strict');let browser;
(async()=>{
browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto((process.env.TEST_URL||'http://127.0.0.1:8002')+'/static/training.html');await page.waitForFunction(()=>document.querySelector('#label').options.length===25);
await page.click('#dictionary summary');
await page.setInputFiles('#wordfile',{name:'words.txt',mimeType:'text/plain',buffer:Buffer.from('\uFEFFКнига\nКомпьютер\nКНИГА\nСпасибо','utf8')});
await page.click('#importWords');await page.getByText('Добавлено: 2. Дубликатов: 2.',{exact:true}).waitFor();
assert.equal(await page.locator('#label option').count(),27);
await page.reload();await page.waitForFunction(()=>document.querySelector('#label').options.length===27);
await page.click('#training summary');await page.click('#dictionary summary');
await page.selectOption('#label',{label:'Книга'});assert.match(await page.locator('#label').inputValue(),/^custom_/);
await page.setInputFiles('#wordfile',{name:'words.json',mimeType:'application/json',buffer:Buffer.from('["Телефон","Книга"]','utf8')});await page.click('#importWords');
await page.getByText('Добавлено: 1. Дубликатов: 1.',{exact:true}).waitFor();
assert.equal(await page.locator('#label option').count(),28);assert.deepEqual(errors,[]);
console.log('PASS TXT/JSON import; UTF-8 BOM; duplicate skipping; persistent vocabulary after reload; custom recording labels.');await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
