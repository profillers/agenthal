"""Isolated, no-fetch website wrapper source exports and official webOS packaging."""
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import json
import re
import unicodedata
from urllib.parse import urlsplit
import struct
import zlib
import zipfile

from functools import wraps
from threading import BoundedSemaphore

from flask import jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge


# Per-process bound; multi-worker deployments multiply this by worker count.
_CAPACITY = BoundedSemaphore(2)


def _bounded(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not _CAPACITY.acquire(blocking=False):
            return jsonify(error='Uygulama üretimi şu anda yoğun. Kısa süre sonra tekrar deneyin.'), 429, {'Retry-After': '10'}
        try:
            return fn(*args, **kwargs)
        except RequestEntityTooLarge:
            return jsonify(error='İstek çok büyük. Daha kısa uygulama bilgileri gönderin.'), 413
        finally:
            _CAPACITY.release()
    return wrapped


_JAVA_WORDS = set('abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for goto if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null _ record sealed permits var yield'.split())
_RESERVED = ('android', 'java', 'javax', 'kotlin', 'sun')
_RESERVED_PREFIXES = ('com.android', 'com.apple', 'com.webos', 'com.palm', 'com.lge', 'org.webosports')


def _validate(data):
    if not isinstance(data, dict):
        raise ValueError('Geçerli bir JSON nesnesi gönderin.')
    if data.get('rights_confirmed') is not True:
        raise ValueError('Siteyi uygulamaya dönüştürme haklarını açıkça onaylayın.')
    if data.get('platform') not in ('webos', 'android', 'ios'):
        raise ValueError('webOS, Android veya iOS platformunu seçin.')
    name = data.get('name')
    if not isinstance(name, str) or not 1 <= len(name) <= 60 or not name.strip() or any(unicodedata.category(c).startswith('C') for c in name):
        raise ValueError('Uygulama adı kontrol karakteri içermeyen 1–60 karakter olmalıdır.')
    ident = data.get('app_id')
    if (not isinstance(ident, str) or len(ident) > 120
            or not re.fullmatch(r'[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*){2,}', ident)
            or any(part in _JAVA_WORDS for part in ident.split('.'))
            or ident.split('.')[0] in _RESERVED
            or any(ident == prefix or ident.startswith(prefix + '.') for prefix in _RESERVED_PREFIXES)):
        raise ValueError('Uygulama kimliği en az üç küçük harfli ters alan adı bölümü içermeli; ayrılmış adlar kullanılamaz (ör. tech.sirket.uygulama).')
    version = data.get('version')
    if not isinstance(version, str) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})', version):
        raise ValueError('Sürüm 1.0.0 biçiminde, her bölümü 0–999 arasında olmalıdır.')
    url = data.get('url')
    if (not isinstance(url, str) or not 1 <= len(url) <= 2048 or not url.isascii()
            or any(ord(c) <= 32 or ord(c) >= 127 for c in url) or any(c in url for c in '\\?#')
            or re.search(r'%(?:0[0-9a-f]|1[0-9a-f]|7f)', url, re.I)):
        raise ValueError('Sorgu, parça, boşluk veya kontrol karakteri içermeyen açık HTTPS adresi girin.')
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ''
        labels = host.split('.')
        valid = (parsed.scheme == 'https' and parsed.username is None and parsed.password is None
                 and parsed.port in (None, 443) and parsed.netloc.lower() in (host, host + ':443')
                 and re.fullmatch(r"(?:[A-Za-z0-9._~!$&'()*+,;=:@/-]|%[0-9A-Fa-f]{2})*", parsed.path)
                 and len(host) <= 253 and len(labels) >= 2
                 and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part) for part in labels)
                 and re.fullmatch(r'[a-z]{2,63}', labels[-1])
                 and labels[-1] not in ('localhost', 'local', 'internal', 'test', 'invalid', 'onion', 'lan', 'home', 'arpa')
                 and host != 'localhost' and not host.endswith('.localhost'))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('Yalnızca standart HTTPS portunda açık alan adı kullanın; IP, yerel adres veya kullanıcı bilgisi kabul edilmez.')
    return dict(url=url, name=name, app_id=ident, version=version, platform=data['platform'])


def _icon():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 80, 80, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\x00' + bytes((28, 104, 176)) * 80) * 80)) + chunk(b'IEND', b''))


def _webos(data):
    info = dict(id=data['app_id'], title=data['name'], main='index.html', type='web', icon='icon.png', version=data['version'], vendor='AgentHAL')
    url = json.dumps(data['url'], ensure_ascii=True).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    return {'appinfo.json': json.dumps(info, ensure_ascii=False), 'icon.png': _icon(),
            'index.html': '<!doctype html><html><head><meta charset="utf-8"><title>AgentHAL</title></head><body><script>location.replace(' + url + ');</script><noscript>JavaScript ve internet bağlantısı gereklidir.</noscript></body></html>',
            'README.md': '''# LG webOS hosted uygulama
Bu proje internet bağlantısı ve erişilebilir bir HTTPS sitesi gerektirir. Site sunucudan indirilmez; TV doğrudan siteye yönlendirilir.
LG webOS CLI kurun. Bu klasörde paketleyin:
```
ares-package . -o ../output
ares-install --device YOUR_TV ../output/APP_PACKAGE.ipk
ares-launch --device YOUR_TV APP_ID
```
YOUR_TV, APP_PACKAGE ve APP_ID yer tutucularını kendi değerlerinizle değiştirin.
TV'de Developer Mode ve CLI cihaz eşleştirmesi gerekir. Developer Mode kurulumu geçicidir ve oturumu yenilemek gerekebilir.
LG mağaza incelemesi/onayı garanti edilmez. Siteyi gerçek TV'de test edin; kumanda, odak ve geri tuşu uyumluluğu siteye bağlıdır.
Kaynak: https://webostv.developer.lge.com/develop/getting-started/web-app-types
'''}


def _android(data):
    from html import escape
    ident = data['app_id']
    title = escape(data['name'].replace('\\', '\\\\').replace('"', '\\"').replace("'", "\\'"))
    java = '''package __PACKAGE__;

import android.app.Activity;
import android.content.Intent;
import android.content.ActivityNotFoundException;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.*;
import android.widget.*;

public class MainActivity extends Activity {
    private static final String START = __URL__;
    private final Uri home = Uri.parse(START);
    private WebView web;
    private TextView status;
    private ProgressBar progress;
    private boolean failed;
    private boolean safeHttps(Uri uri) {
        return uri != null && "https".equalsIgnoreCase(uri.getScheme())
            && uri.getHost() != null && uri.getUserInfo() == null
            && (uri.getPort() == -1 || uri.getPort() == 443);
    }
    private boolean trusted(Uri uri) {
        return safeHttps(uri) && home.getHost().equalsIgnoreCase(uri.getHost());
    }
    private boolean route(Uri uri, boolean mainFrame) {
        if (trusted(uri)) return false;
        if (mainFrame && safeHttps(uri)) {
            try {
                Intent intent = new Intent(Intent.ACTION_VIEW, uri);
                intent.addCategory(Intent.CATEGORY_BROWSABLE);
                startActivity(intent);
            } catch (ActivityNotFoundException ex) { status.setText("Tarayıcı bulunamadı."); }
        }
        return true;
    }
    @Override public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });
        LinearLayout tools = new LinearLayout(this);
        Button back = new Button(this); back.setText("Geri");
        back.setOnClickListener(v -> onBackInvoked()); tools.addView(back);
        Button retry = new Button(this); retry.setText("Yenile");
        retry.setOnClickListener(v -> { if (trusted(Uri.parse(web.getUrl() == null ? START : web.getUrl()))) web.reload(); else web.loadUrl(START); });
        tools.addView(retry); root.addView(tools);
        status = new TextView(this); root.addView(status);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        root.addView(progress);
        web = new WebView(this);
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportMultipleWindows(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSafeBrowsingEnabled(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                if (r.isForMainFrame() && !trusted(r.getUrl())) {
                    return new WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden",
                        java.util.Collections.emptyMap(), new java.io.ByteArrayInputStream(
                            "Bu adrese gezinme engellendi.".getBytes(java.nio.charset.StandardCharsets.UTF_8)));
                }
                return null;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return route(r.getUrl(), r.isForMainFrame());
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, String url) {
                return route(Uri.parse(url), true);
            }
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap icon) {
                if (!trusted(Uri.parse(url))) {
                    v.stopLoading();
                    failed = true; progress.setVisibility(View.GONE);
                    status.setText("Bu adrese gezinme engellendi.");
                    return;
                }
                failed = false; status.setText("Yükleniyor…"); progress.setVisibility(View.VISIBLE);
            }
            @Override public void onPageFinished(WebView v, String url) {
                progress.setVisibility(View.GONE); if (!failed) status.setText("");
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) { failed = true; status.setText("Sayfa yüklenemedi. Bağlantınızı kontrol edip Yenile düğmesine basın."); }
            }
            @Override public void onReceivedSslError(WebView v, SslErrorHandler handler, android.net.http.SslError e) {
                handler.cancel(); failed = true; status.setText("Güvenli bağlantı kurulamadı.");
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView v, int value) { progress.setProgress(value); }
        });
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::onBackInvoked);
        }
        if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) web.loadUrl(START);
    }
    private void onBackInvoked() { if (web.canGoBack()) web.goBack(); else finish(); }
    @Override public void onBackPressed() { onBackInvoked(); }
    @Override protected void onSaveInstanceState(Bundle state) { web.saveState(state); super.onSaveInstanceState(state); }
    @Override protected void onDestroy() { web.destroy(); super.onDestroy(); }
}
'''.replace('__PACKAGE__', ident).replace('__URL__', json.dumps(data['url']))
    manifest = '''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
  <uses-permission android:name="android.permission.INTERNET"/>
  <application android:label="@string/app_name" android:icon="@drawable/app_icon" android:allowBackup="false" android:usesCleartextTraffic="false" android:theme="@android:style/Theme.Material.Light.NoActionBar" android:enableOnBackInvokedCallback="true">
    <activity android:name=".MainActivity" android:exported="true">
      <intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>
    </activity>
  </application>
</manifest>
'''
    return {
        'settings.gradle': "pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }\ndependencyResolutionManagement { repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS); repositories { google(); mavenCentral() } }\nrootProject.name = 'SiteWrapper'\ninclude ':app'\n",
        'build.gradle': "plugins { id 'com.android.application' version '8.9.2' apply false }\n",
        'gradle.properties': 'org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8\n',
        'app/build.gradle': "plugins { id 'com.android.application' }\nandroid {\n namespace '" + ident + "'\n compileSdk 35\n buildToolsVersion '35.0.0'\n defaultConfig { applicationId '" + ident + "'; minSdk 30; targetSdk 35; versionCode 1; versionName '" + data['version'] + "' }\n compileOptions { sourceCompatibility JavaVersion.VERSION_17; targetCompatibility JavaVersion.VERSION_17 }\n}\n",
        'app/src/main/AndroidManifest.xml': manifest,
        'app/src/main/java/' + ident.replace('.', '/') + '/MainActivity.java': java,
        'app/src/main/res/values/strings.xml': '<resources><string name="app_name" formatted="false">"' + title + '"</string></resources>',
        'app/src/main/res/drawable/app_icon.xml': '<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="80dp" android:height="80dp" android:viewportWidth="80" android:viewportHeight="80"><path android:fillColor="#1C68B0" android:pathData="M0,0h80v80h-80z"/><path android:fillColor="#FFFFFF" android:pathData="M20,20h40v40h-40z"/></vector>',
        '.gitignore': '.gradle/\n.idea/\nlocal.properties\n**/build/\n*.jks\n*.keystore\n',
        'README.md': '''# Android kaynak projesi — APK değildir
Sunucu Android derlemesi yapmaz; ZIP derlenmiş APK içermez. İnternet gereklidir.
Sabit araç zinciri: Android Gradle Plugin 8.9.2, Gradle 8.11.1, JDK 17, Android SDK 35 ve Build Tools 35.0.0; en az Android 11 (API 30).
Android Studio'da klasörü açın, Gradle JDK olarak JDK 17 ve yerel Gradle 8.11.1 seçin. SDK Manager ile SDK 35 ve Build Tools 35.0.0 kurun.
Bu ZIP Gradle wrapper JAR içermez. Gradle 8.11.1 kurulu ortamda:
```
gradle wrapper --gradle-version 8.11.1 --distribution-type bin
./gradlew assembleDebug
```
APK: app/build/outputs/apk/debug/app-debug.apk. Mağaza sürümünden önce versionCode artırın, kendi simgenizi ekleyin ve Android Studio imzalı sürüm akışını kullanın; anahtarları ZIP'e koymayın.
Gezinme yönlendirmesi en iyi çaba yaklaşımıdır: aynı HTTPS sunucusu ve standart port hedeflenir; shouldOverrideUrlLoading ile yakalanan diğer HTTPS ana çerçeve gezinmeleri tarayıcıda açılır. shouldInterceptRequest ana çerçevede güvenilmeyen ilk istekleri yöntemden bağımsız engeller; harici POST istekleri tarayıcıya iletilmez. Aynı kökenli POST desteklenir. shouldOverrideUrlLoading POST için çağrılmaz; shouldInterceptRequest yönlendirme zincirinin yalnız ilk adresi için çağrılır. onPageStarted güvenilmeyen gezinmeleri durdurmaya çalışır, ancak istek gönderilmiş olabilir. POST ve çapraz köken yönlendirmeleri için bu kontroller sertleştirilmiş bir güvenlik sınırı değildir ve istek güvenlik duvarı oluşturmaz. Yalnızca sahibi olduğunuz güvenilir siteler için kullanın; giriş ve ödeme akışlarını, formları ve yönlendirmeleri gerçek cihazda test edin. HTTP, intent:, dosya ve özel şemalar gezinme denetimlerinde reddedilir. JavaScript köprüsü yoktur. Alt kaynaklar sitenin CSP politikasına bağlıdır.
Dosya yükleme, indirme, kamera/mikrofon, açılır pencereler ve özel oturum açma akışları ek geliştirme gerektirebilir. Mağaza onayı garanti edilmez. Gerçek cihazda gezinme, çerezler, oturum açma ve geri davranışını test edin.
Araç uyumluluğu: https://developer.android.com/build/releases/agp-8-9-0-release-notes
Güvenli gezinme: https://developer.android.com/privacy-and-security/risks/unsafe-uri-loading
''',
    }


def _ios(data):
    import plistlib
    project = {
        'name': 'SiteWrapper', 'options': {'minimumXcodeGenVersion': '2.42.0', 'deploymentTarget': {'iOS': '16.0'}},
        'settings': {'base': {'SWIFT_VERSION': '5.0', 'IPHONEOS_DEPLOYMENT_TARGET': '16.0'}},
        'targets': {'SiteWrapper': {
            'type': 'application', 'platform': 'iOS',
            'sources': ['Sources', {'path': 'Resources', 'buildPhase': 'resources'}],
            'settings': {'base': {'PRODUCT_BUNDLE_IDENTIFIER': data['app_id'], 'INFOPLIST_FILE': 'Info.plist',
                                   'INFOPLIST_EXPAND_BUILD_SETTINGS': 'NO', 'GENERATE_INFOPLIST_FILE': 'NO',
                                   'PRODUCT_NAME': 'SiteWrapper', 'CURRENT_PROJECT_VERSION': '1',
                                   'MARKETING_VERSION': data['version'], 'CODE_SIGN_STYLE': 'Automatic',
                                   'TARGETED_DEVICE_FAMILY': '1,2'}}}},
    }
    info = {'CFBundleDevelopmentRegion': 'tr', 'CFBundleExecutable': 'SiteWrapper',
            'CFBundleIdentifier': data['app_id'], 'CFBundleInfoDictionaryVersion': '6.0',
            'CFBundleName': 'SiteWrapper', 'CFBundleDisplayName': data['name'], 'CFBundlePackageType': 'APPL',
            'CFBundleShortVersionString': data['version'], 'CFBundleVersion': '1',
            'LSRequiresIPhoneOS': True, 'UILaunchScreen': {},
            'UISupportedInterfaceOrientations': ['UIInterfaceOrientationPortrait', 'UIInterfaceOrientationLandscapeLeft', 'UIInterfaceOrientationLandscapeRight']}
    swift = '''import SwiftUI
import WebKit
import UIKit

private struct SiteConfig: Decodable {
    let url: URL
    let title: String
    static let current: SiteConfig = {
        guard let resource = Bundle.main.url(forResource: "Config", withExtension: "json"),
              let data = try? Data(contentsOf: resource),
              let config = try? JSONDecoder().decode(SiteConfig.self, from: data) else {
            fatalError("Uygulama ayarları okunamadı.")
        }
        return config
    }()
}

@MainActor final class Browser: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate {
    let web: WKWebView
    @Published var loading = true
    @Published var error: String?
    @Published var canGoBack = false
    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        web = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.load(URLRequest(url: SiteConfig.current.url))
    }
    private func safeHTTPS(_ url: URL) -> Bool {
        url.scheme?.lowercased() == "https" && url.host != nil && url.user == nil && url.password == nil
            && (url.port == nil || url.port == 443)
    }
    private func sameOrigin(_ url: URL) -> Bool {
        safeHTTPS(url) && url.host?.lowercased() == SiteConfig.current.url.host?.lowercased()
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if sameOrigin(url) && action.targetFrame != nil {
            decisionHandler(.allow)
        } else {
            decisionHandler(.cancel)
            if action.targetFrame?.isMainFrame != false && safeHTTPS(url) {
                UIApplication.shared.open(url)
            }
        }
    }
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? { nil }
    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        loading = true; error = nil
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loading = false; canGoBack = webView.canGoBack
    }
    private func fail(_ value: Error) {
        loading = false
        if (value as NSError).code != NSURLErrorCancelled {
            error = "Sayfa yüklenemedi. Bağlantınızı kontrol edip tekrar deneyin."
        }
        canGoBack = web.canGoBack
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError value: Error) { fail(value) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError value: Error) { fail(value) }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        loading = false; error = "Web görünümü durdu. Tekrar deneyin."
    }
    func back() { if web.canGoBack { web.goBack() } }
    func retry() {
        error = nil
        if let url = web.url, sameOrigin(url) { web.reload() }
        else { web.load(URLRequest(url: SiteConfig.current.url)) }
    }
}

private struct WebSurface: UIViewRepresentable {
    @ObservedObject var browser: Browser
    func makeUIView(context: Context) -> WKWebView { browser.web }
    func updateUIView(_ uiView: WKWebView, context: Context) {}
}

private struct ContentView: View {
    @StateObject private var browser = Browser()
    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button("Geri") { browser.back() }.disabled(!browser.canGoBack)
                Spacer()
                Text(SiteConfig.current.title).lineLimit(1)
                Spacer()
                Button("Yenile") { browser.retry() }
            }.padding()
            if browser.loading { ProgressView("Yükleniyor…").padding() }
            if let error = browser.error {
                Text(error).foregroundColor(.red).padding()
                Button("Tekrar dene") { browser.retry() }.padding()
            }
            WebSurface(browser: browser)
        }
    }
}

@main struct SiteWrapperApp: App {
    var body: some Scene { WindowGroup { ContentView() } }
}
'''
    return {
        'project.yml': json.dumps(project, ensure_ascii=False, indent=2),
        'Info.plist': plistlib.dumps(info),
        'Resources/Config.json': json.dumps({'url': data['url'], 'title': data['name']}, ensure_ascii=False),
        'Sources/SiteWrapperApp.swift': swift,
        '.gitignore': '*.xcodeproj/\nDerivedData/\n*.xcarchive\n*.ipa\n',
        'README.md': '''# iOS kaynak projesi — IPA değildir
Bu ZIP SwiftUI + WKWebView kaynakları ve XcodeGen tanımıdır; sunucuda iOS derlemesi yapılmaz. İnternet gereklidir.
Sabit referans araç zinciri: macOS, Xcode 16.2 (Swift 5 dil modu, iOS 16+ hedefi) ve XcodeGen 2.42.0. Daha yeni Xcode sürümlerini ayrıca test edin; mağaza gönderimi güncel SDK gerektirebilir.
XcodeGen 2.42.0 sürümünü resmi sürüm sayfasından kurun, sürümü `xcodegen --version` ile doğrulayın. Proje kökünde:
```
xcodegen generate
open SiteWrapper.xcodeproj
```
Xcode'da Signing & Capabilities bölümünde kendi Apple hesabınızı ve Team seçiminizi yapın; benzersiz Bundle Identifier kullanın. Gerçek cihaz kurulumu ve IPA dağıtımı macOS/Xcode, uygun Apple yetkileri ve imzalama gerektirir. Simulator çalıştırması için uygun simülatör hedefini seçin. Product > Archive ile arşivleyip Organizer üzerinden imzalı dağıtım yapın; bu ZIP tek başına telefona kurulmaz.
Kendi AppIcon görsellerinizi Asset Catalog'a ekleyin; varsayılan proje mağaza görselleri içermez. Sürüm/derleme numarasını yayın öncesinde artırın. İnceleme ve App Store onayı garanti edilmez; yalnız web sitesi sarmalayan uygulamalar asgari işlevsellik incelemesinde reddedilebilir.
Aynı HTTPS kökeninde gezinme WKWebView içinde, diğer HTTPS sayfaları sistem tarayıcısında açılır. HTTP ve özel şemalar engellenir. ATS gevşetilmez; JavaScript mesaj köprüsü yoktur. Alt kaynaklar sitenin politikalarına bağlıdır. Kamera, mikrofon, dosya aktarımı ve özel kimlik doğrulama akışları ek geliştirme gerektirebilir. Gerçek cihazda test edin.
XcodeGen: https://github.com/yonaskolb/XcodeGen/releases/tag/2.42.0
WKNavigationDelegate: https://developer.apple.com/documentation/webkit/wknavigationdelegate
''',
    }


def _zip(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    output.seek(0)
    return output


def _package_webos(app, data):
    binary = app.config.get('WEBOS_PACKAGE_BIN') or os.environ.get('WEBOS_PACKAGE_BIN') or 'ares-package'
    executable = shutil.which(binary)
    if not executable:
        raise OSError('webOS paketleme aracı bulunamadı.')
    base = Path(app.config.get('DATA_DIR') or os.environ.get('TMPDIR') or tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sitewrap-', dir=base) as directory:
        root = Path(directory)
        source, output = root / 'source', root / 'output'
        source.mkdir()
        output.mkdir()
        for name, content in _webos(data).items():
            (source / name).write_bytes(content if isinstance(content, bytes) else content.encode('utf-8'))
        env = {key: os.environ[key] for key in (
            'PATH', 'LANG', 'LANGUAGE', 'LC_ALL', 'LC_CTYPE', 'TZ', 'SystemRoot', 'WINDIR'
        ) if key in os.environ}
        env.update(HOME=str(root), TMPDIR=str(root))
        subprocess.run([executable, str(source), '-o', str(output)], cwd=root,
                       env=env, timeout=45, check=True, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        packages = list(output.glob('*.ipk'))
        if len(packages) != 1 or packages[0].is_symlink() or not packages[0].is_file():
            raise OSError('Geçerli paket üretilmedi.')
        if not 8 < packages[0].stat().st_size <= 8 * 1024 * 1024:
            raise OSError('Paket boyutu geçersiz.')
        payload = packages[0].read_bytes()
        if not payload.startswith(b'!<arch>\n'):
            raise OSError('Paket biçimi geçersiz.')
        return io.BytesIO(payload)


def register_sitewrap(app, authorized):
    @app.get('/uygulama-cevirici/')
    def sitewrap_page():
        return render_template('sitewrap.html', authenticated=authorized())

    @app.post('/api/sitewrap/webos')
    @app.protect
    @_bounded
    def sitewrap_webos():
        try:
            data = _validate(request.get_json(silent=True))
            if data['platform'] != 'webos':
                raise ValueError('IPK paketi için webOS platformunu seçin.')
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        try:
            output = _package_webos(app, data)
        except (OSError, subprocess.SubprocessError):
            return jsonify(error='Resmî webOS paketleme aracı kullanılamıyor veya paket oluşturulamadı. Daha sonra tekrar deneyin.'), 503
        return send_file(output, mimetype='application/octet-stream', as_attachment=True,
                         download_name=data['app_id'] + '_' + data['version'] + '_all.ipk', conditional=False)

    @app.post('/api/sitewrap/export')
    @app.protect
    @_bounded
    def sitewrap_export():
        try:
            data = _validate(request.get_json(silent=True))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        files = {'android': _android, 'ios': _ios, 'webos': _webos}[data['platform']](data)
        return send_file(_zip(files), mimetype='application/zip', as_attachment=True, download_name='agenthal-' + data['platform'] + '.zip', conditional=False)
