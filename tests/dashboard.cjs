// Test the actual dashboard script with stub controls. Does not check CSS layout.
const fs=require('node:fs'),assert=require('node:assert/strict');
const html=fs.readFileSync('index.html','utf8');
const elements=new Map([...html.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],{textContent:''}]));
const document={getElementById:id=>elements.get(id)};
for(const m of html.matchAll(/<button id="(rev|mem|ch|unsupported)">(.*?)<\/button>/g))elements.get(m[1]).textContent=m[2];
elements.get('month').value='2025-03';
elements.get('scenario').value='fanout';
const cases=fs.readFileSync('data/cases.csv','utf8').trim().split(/\r?\n/).slice(1).map(s=>s.split(','));
eval(html.split('<script>')[1].split('</script>')[0]+`
assert.equal($('badge').textContent,'Blocked');
assert($('content').innerHTML.includes('$3,168'));
assert.equal($('account').value,'10045');
assert($('trace').innerHTML.includes('$72'));
$('prev').onclick();
assert.equal($('account').value,'10039');
$('next').onclick();
assert.equal($('account').value,'10045');
$('account').value='10037';
$('account').onchange();
assert($('trace').innerHTML.includes('The bill is correct'));
$('fix').onclick();
assert.equal($('badge').textContent,'Draft');
assert($('content').innerHTML.includes('+$1,037'));
$('unsupported').onclick();
$('approve').onclick();
assert.equal($('badge').textContent,'Review question');
$('ch').onclick();
assert($('content').innerHTML.includes('7.81%'));
$('approve').onclick();
assert.equal($('badge').textContent,'Approved');
$('scenario').value='swap';render();
assert.equal($('badge').textContent,'Blocked');
assert($('content').innerHTML.includes('10033'));
assert($('content').innerHTML.includes('+$20'));
assert($('last').textContent.includes('$11,380'));
$('scenario').value='stale';render();
assert($('last').textContent.includes('$11,380'));
$('reset').onclick();
for(const m of Object.keys(data.runs)){
 $('month').value=m;
 for(const mode of Object.keys(data.runs[m])){
  $('scenario').value=mode;
  render();
  const records=traces[m][mode];
  if(records){
   const audit=active().audit;
   assert.equal(Object.keys(records).length,audit.errors);
   let difference=0;
   for(const [id,row] of Object.entries(records)){
    $('account').value=id;
    $('account').onchange();
    const html=$('trace').innerHTML;
    assert(html.includes('>'+usd(row.result[0])+'</td>'));
    assert(html.includes('>'+usd(row.source[0])+'</td>'));
    assert(!/NaN|undefined/.test(html));
    difference+=row.result[0]-row.source[0];
   }
   assert.equal(difference,audit.proposed-audit.control);
  }
  for(const [q,k] of cases){
   $('ask').value=q;ask();
   assert.equal(metric,k);
   if(mode!=='clean'){
    assert.equal($('badge').textContent,'Blocked');
    assert($('buttons').hidden);
   }else{
    assert.equal($('buttons').hidden,k==='review');
   }
   assert(!/undefined|NaN/.test($('content').innerHTML));
  }
 }
}
$('reset').onclick();$('fix').onclick();$('reject').onclick();
assert.equal($('badge').textContent,'Rejected');
console.log('Dashboard checks passed for 336 question / period / scenario combinations and review controls');
`);
