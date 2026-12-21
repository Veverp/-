const assert=require('node:assert/strict');
(async()=>{
const {WordStream}=await import(require('node:url').pathToFileURL(require('node:path').join(__dirname,'static/word-stream.js')));
const stream=new WordStream();const yes={accepted:true,label:'да',word:'да'},home={accepted:true,label:'дом',word:'дом'},none={accepted:false};
assert.equal(stream.push(yes,0),null);assert.equal(stream.push(yes,350),null);assert.equal(stream.push(yes,700),'да');
assert.equal(stream.push(yes,1050),null);
assert.equal(stream.push(home,1400),null);assert.equal(stream.push(home,1750),null);assert.equal(stream.push(home,2100),'дом');
assert.deepEqual(stream.words,['да','дом']);
stream.push(none,2450);stream.push(none,2800);stream.push(none,3150);
stream.push(home,3500);stream.push(home,3850);assert.equal(stream.push(home,4200),'дом');
stream.clear();assert.deepEqual(stream.words,[]);
console.log('PASS stable word accumulation, no duplicate spam, consecutive different signs without a blank, same-word reset, clear.');
})().catch(e=>{console.error(e);process.exitCode=1;});
