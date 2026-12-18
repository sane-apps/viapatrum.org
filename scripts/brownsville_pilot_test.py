"""Run with python3 on Blink. No live YouTube requests or persistent mock IDs."""
import unittest
import subprocess
from pathlib import Path
from brownsville_pilot import content, render

IDS = dict(sermon='a'*11, worship='b'*11)


class TestPilot(unittest.TestCase):
    def test_scope(self):
        for ids in ({},dict(IDS,sermon='?'),dict(IDS,worship=IDS['sermon']),dict(IDS,extra='c'*11)):
            with self.assertRaises(ValueError):
                content(ids)

    def test_clock(self):
        d=content(IDS)
        self.assertEqual(len(d['sermon']['line']),1208)
        self.assertEqual(d['sermon']['line'][0]['start'],0)
        self.assertTrue(d['sermon']['line'][0]['text'].startswith('This may seem'))
        self.assertEqual(d['sermon']['ref'][0]['start'],130)
        self.assertEqual([x['start'] for x in d['worship']['chapter']],[0,218,359])
        self.assertEqual([x['start'] for x in d['sermon']['chapter']],[0,2390,2461,3253])

    def test_player(self):
        path=next(Path('/opt/saneapps/venvs/core/lib').glob('python*/site-packages/playwright/driver/package'))
        subprocess.run(['node','-e',"""
const {chromium}=require(process.argv[1]),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:360,height:800}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>route.fulfill({status:200,contentType:'text/html',body:'<html>mock</html>'}));
 await page.setContent(require('fs').readFileSync(0,'utf8'));
 page.setDefaultTimeout(3500);
 assert.equal(await page.locator('iframe').count(),1);
 const src=()=>page.locator('iframe').getAttribute('src');
 assert.match(await src(),/aaaaaaaaaaa.*start=0/);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=360));
 await page.fill('input','Revelation 19:6');
 await page.click('#rows button:first-child');
 assert.match(await src(),/start=130&/);
 await page.click('[data-tab=line]');
 assert.equal(await page.locator('#rows button').count(),1208);
 await page.fill('input','this may seem');
 assert(await page.locator('#rows button').count());
 await page.click('[data-key=worship]');
 assert.equal(await page.inputValue('input'),'');
 assert.equal(await page.locator('#tabs button').count(),1);
 assert.equal(await page.isVisible('#books'),false);
 await page.click('#rows button:nth-child(2)');
 assert.match(await src(),/bbbbbbbbbbb.*start=218&/);
 assert.match(await page.getAttribute('#watch','href'),/bbbbbbbbbbb&t=218s/);
 await page.click('[data-key=sermon]');
 assert(await page.isVisible('#books'));
 assert.match(await src(),/aaaaaaaaaaa.*start=0/);
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
""",str(path)],input=render(IDS),text=True,check=True,timeout=60)


if __name__=='__main__':
    unittest.main()
