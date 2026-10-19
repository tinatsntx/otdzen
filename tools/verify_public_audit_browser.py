# Local-only browser regression: start the web app on 3100 and a disposable,
# deterministic API on 8000 first. No live providers or credentials permitted.
# Run: python tools/verify_public_audit_browser.py fixed /tmp/audit-evidence
import asyncio, json, sys, time, re
from pathlib import Path
from playwright.async_api import async_playwright

OUT=Path(sys.argv[2] if len(sys.argv)>2 else '/tmp/audit-evidence')
OUT.mkdir(parents=True, exist_ok=True)
QUOTE='2026 Toyota Camry LE\nDealer: Synthetic Test\nsale price $30000\nprotection package $900\ndoc fee $225\ntax $1875\nregistration $200\nOTD $33200'
PHASE=sys.argv[1] if len(sys.argv)>1 else 'baseline'

async def run():
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        results=[]
        for width, mode in [(390,'paste'),(390,'upload'),(375,'paste'),(430,'upload'),(1280,'paste')]:
            ctx=await browser.new_context(viewport={'width':width,'height':844},is_mobile=width<768,has_touch=width<768)
            await ctx.route('**/*',lambda route: route.continue_() if route.request.url.startswith(('http://127.0.0.1:3100','http://127.0.0.1:8000')) else route.abort())
            page=await ctx.new_page()
            errors=[]
            page.on('pageerror',lambda error: errors.append(str(error)))
            start=time.perf_counter()
            await page.goto('http://127.0.0.1:3100/audit',wait_until='domcontentloaded')
            await page.get_by_role('button',name=re.compile('^Paste quote text')).wait_for()
            ready=time.perf_counter()
            if mode=='paste':
                await page.get_by_role('button',name=re.compile('^Paste quote text')).click()
                await page.get_by_role('textbox',name='Paste the dealer offer or email here').fill(QUOTE)
            else:
                await page.locator('#public-audit-file-upload').set_input_files({'name':'synthetic-quote.txt','mimeType':'text/plain','buffer':QUOTE.encode()})
            submitted=time.perf_counter()
            await page.get_by_role('button',name='Audit pasted quote' if mode=='paste' else 'Audit selected quote',exact=True).click()
            await page.get_by_role('heading',name='Your clean OTD teardown is ready.').wait_for(timeout=30000)
            end=time.perf_counter()
            await page.screenshot(path=str(OUT/f'{PHASE}-{width}-{mode}.png'),full_page=True)
            results.append(dict(width=width,mode=mode,ready_ms=round((ready-start)*1000),submit_to_result_ms=round((end-submitted)*1000),navigation_to_result_ms=round((end-start)*1000),errors=errors,overflow=await page.evaluate('document.documentElement.scrollWidth > innerWidth')))
            (OUT/f'{PHASE}.json').write_text(json.dumps(results,indent=2))
            await ctx.close()
        ctx=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
        held=[]
        async def delay_js(route):
            if route.request.url.endswith('.js'):
                held.append(route)
            else:
                await route.continue_() if route.request.url.startswith(('http://127.0.0.1:3100','http://127.0.0.1:8000')) else await route.abort()
        await ctx.route('**/*',delay_js)
        page=await ctx.new_page()
        await page.goto('http://127.0.0.1:3100/audit',wait_until='commit')
        await page.get_by_role('button',name=re.compile('^Paste quote text')).wait_for()
        text=await page.locator('body').inner_text()
        results.append(dict(case='chunks_held',getting_ready='The audit tool is getting ready' in text,paste_buttons=await page.get_by_role('button',name=re.compile('^Paste quote text')).count(),paste_disabled=await page.get_by_role('button',name=re.compile('^Paste quote text')).is_disabled()))
        await page.screenshot(path=str(OUT/f'{PHASE}-chunks-held.png'),full_page=True)
        for route in held: await route.abort()
        await ctx.close()
        ctx=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
        await ctx.route('**/*',lambda route: route.continue_() if route.request.url.startswith(('http://127.0.0.1:3100','http://127.0.0.1:8000')) else route.abort())
        page=await ctx.new_page()
        await page.clock.install()
        await page.route('**/api/public/quote-audit',lambda route: None)
        await page.goto('http://127.0.0.1:3100/audit')
        await page.get_by_role('button',name=re.compile('^Paste quote text')).click()
        await page.get_by_role('textbox',name='Paste the dealer offer or email here').fill(QUOTE)
        await page.get_by_role('button',name='Audit pasted quote',exact=True).click()
        await page.clock.fast_forward(100000)
        results.append(dict(case='response_never_arrives_100s',submit_disabled=await page.get_by_role('button',name='Audit pasted quote',exact=True).is_disabled(),error=await page.locator('#audit-error').inner_text() if await page.locator('#audit-error').count() else None))
        if PHASE != 'baseline':
            assert results[-1]['submit_disabled'] is False
            assert 'The audit response could not be loaded. Your input is still here. Try again or paste the quote text.' in results[-1]['error']
            await page.unroute('**/api/public/quote-audit')
            await page.get_by_role('button',name='Audit pasted quote',exact=True).click()
            await page.get_by_role('heading',name='Your clean OTD teardown is ready.').wait_for()
            results.append(dict(case='timeout_then_retry',passed=True))
        await ctx.close()
        if PHASE != 'baseline':
            for failure in ['503','malformed','heic']:
                ctx=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
                await ctx.route('**/*',lambda route: route.continue_() if route.request.url.startswith(('http://127.0.0.1:3100','http://127.0.0.1:8000')) else route.abort())
                page=await ctx.new_page()
                await page.goto('http://127.0.0.1:3100/audit')
                await page.locator('#public-audit-file-upload').set_input_files({'name':'synthetic.heic' if failure=='heic' else 'synthetic.txt','mimeType':'image/heic' if failure=='heic' else 'text/plain','buffer':QUOTE.encode()})
                if failure != 'heic':
                    await page.route('**/api/public/quote-audit',lambda route: route.fulfill(status=503 if failure=='503' else 200,body='unavailable',content_type='text/plain'))
                    await page.get_by_role('button',name='Audit selected quote',exact=True).click()
                await page.locator('#audit-error').wait_for()
                await page.get_by_role('button',name='Paste the offer text instead',exact=True).click()
                assert await page.locator('#public-audit-file-upload').evaluate('(input) => input.files.length') == 0
                await page.get_by_role('textbox',name='Paste the dealer offer or email here').fill(QUOTE)
                await page.unroute('**/api/public/quote-audit')
                await page.get_by_role('button',name='Audit pasted quote',exact=True).click()
                await page.get_by_role('heading',name='Your clean OTD teardown is ready.').wait_for()
                assert await page.locator('#audit-error').count() == 0
                results.append(dict(case=f'{failure}_then_paste_recovery',passed=True))
                await ctx.close()
            assert results[5]['getting_ready'] is False
            assert results[5]['paste_disabled'] is False
        assert all(not row.get('errors') and not row.get('overflow') for row in results)
        await browser.close()
    (OUT/f'{PHASE}.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2))
asyncio.run(run())
