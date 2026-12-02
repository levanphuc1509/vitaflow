// Chạy sau `cap add android|ios` để thêm quyền camera/thông báo (chạy lại nhiều lần vẫn an toàn).
//   node scripts/patch-native.js android|ios
const fs = require('fs'), path = require('path');
const target = process.argv[2];
const CAM = 'VitaFlow cần camera để quét mã QR điểm danh và chụp ảnh mâm cơm / ảnh tiến trình của bạn.';
const PHOTO = 'VitaFlow cần truy cập thư viện ảnh để bạn chọn ảnh đăng bài, gửi Coach hoặc lưu ảnh tiến trình.';
function patchAndroid() {
  const p = path.join('android', 'app', 'src', 'main', 'AndroidManifest.xml');
  if (!fs.existsSync(p)) { console.error('Chưa có thư mục android. Chạy: npm run add:android'); process.exit(1); }
  const config = JSON.parse(fs.readFileSync('capacitor.config.json', 'utf8'));
  const applicationId = String(config.appId || '');
  if (!/^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(applicationId)) {
    throw new Error(`appId không phải Android application ID hợp lệ: "${applicationId}".`);
  }
  const activitySource = path.join(__dirname, 'native', 'MainActivity.java');
  const activityCode = fs.readFileSync(activitySource, 'utf8').replace(/^package\s+[\w.]+;/m, `package ${applicationId};`);
  if (!/^package\s+[\w.]+;/m.test(activityCode)) throw new Error(`Không đọc được package trong ${activitySource}.`);
  const activityPath = path.join('android', 'app', 'src', 'main', 'java', ...applicationId.split('.'), 'MainActivity.java');
  fs.mkdirSync(path.dirname(activityPath), { recursive: true });
  fs.writeFileSync(activityPath, activityCode);
  const legacyActivityPath = path.join('android', 'app', 'src', 'main', 'java', 'vn', 'herfitness', 'app', 'MainActivity.java');
  if (legacyActivityPath !== activityPath && fs.existsSync(legacyActivityPath)) {
    const legacyActivity = fs.readFileSync(legacyActivityPath, 'utf8');
    if (/^package vn\.herfitness\.app;/m.test(legacyActivity) && /PREFS = "vitaflow_connection"/.test(legacyActivity)) {
      fs.unlinkSync(legacyActivityPath);
    }
  }
  const gradlePath = path.join('android', 'app', 'build.gradle');
  let gradle = fs.readFileSync(gradlePath, 'utf8');
  for (const [pattern, replacement, label] of [
    [/namespace\s*=\s*"[^"]+"/, `namespace = "${applicationId}"`, 'namespace'],
    [/applicationId\s+"[^"]+"/, `applicationId "${applicationId}"`, 'applicationId']
  ]) {
    if (!pattern.test(gradle)) throw new Error(`Không tìm thấy ${label} trong ${gradlePath}.`);
    gradle = gradle.replace(pattern, replacement);
  }
  fs.writeFileSync(gradlePath, gradle);
  const appName = String(config.appName || 'VitaFlow').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;'
  })[c]);
  const stringsPath = path.join('android', 'app', 'src', 'main', 'res', 'values', 'strings.xml');
  let strings = fs.readFileSync(stringsPath, 'utf8');
  for (const key of ['app_name', 'title_activity_main']) {
    const pattern = new RegExp(`(<string name="${key}">)[\\s\\S]*?(<\\/string>)`);
    if (!pattern.test(strings)) throw new Error(`Không tìm thấy chuỗi Android "${key}" trong ${stringsPath}.`);
    strings = strings.replace(pattern, `$1${appName}$2`);
  }
  fs.writeFileSync(stringsPath, strings);
  let s = fs.readFileSync(p, 'utf8'); const add = [];
  const perms = ['<uses-permission android:name="android.permission.CAMERA" />', '<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />',
    '<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />',
    '<uses-feature android:name="android.hardware.camera" android:required="false" />'];
  for (const x of perms) if (!s.includes(x.match(/android:name="([^"]+)"/)[1])) add.push('    ' + x);
  if (add.length) s = s.replace(/<\/manifest>/, add.join('\n') + '\n</manifest>');
  if (!s.includes('android:scheme="vitaflow"')) {
    const filter = `                    <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="vitaflow" />
            </intent-filter>
`;
    s = s.replace(/<\/activity>/, filter + '        </activity>');
  }
  if (!s.includes('com.google.mlkit.vision.DEPENDENCIES')) s = s.replace(/<\/application>/, '        <meta-data android:name="com.google.mlkit.vision.DEPENDENCIES" android:value="barcode_ui" />\n    </application>');
  s = s.replace('android:allowBackup="true"', 'android:allowBackup="false"');   // dữ liệu sức khoẻ: không sao lưu lên đám mây
  fs.writeFileSync(p, s); console.log(`Android: đã cập nhật tên "${config.appName}", quyền camera/mạng, QR deep link và MainActivity ghép nối.`);
}
function patchIos() {
  const p = path.join('ios', 'App', 'App', 'Info.plist');
  if (!fs.existsSync(p)) { console.error('Chưa có thư mục ios. Chạy: npm run add:ios (trên macOS)'); process.exit(1); }
  let s = fs.readFileSync(p, 'utf8');
  const keys = { NSCameraUsageDescription: CAM, NSPhotoLibraryUsageDescription: PHOTO, NSPhotoLibraryAddUsageDescription: PHOTO };
  for (const [k, v] of Object.entries(keys)) if (!s.includes('<key>' + k + '</key>')) s = s.replace(/<\/dict>\s*<\/plist>/, `\t<key>${k}</key>\n\t<string>${v}</string>\n</dict>\n</plist>`);
  if (!s.includes('ITSAppUsesNonExemptEncryption')) s = s.replace(/<\/dict>\s*<\/plist>/, '\t<key>ITSAppUsesNonExemptEncryption</key>\n\t<false/>\n</dict>\n</plist>');   // chỉ dùng HTTPS chuẩn -> miễn khai báo mã hoá
  if (!s.includes('<key>UIBackgroundModes</key>')) s = s.replace(/<\/dict>\s*<\/plist>/, '\t<key>UIBackgroundModes</key>\n\t<array>\n\t\t<string>remote-notification</string>\n\t</array>\n</dict>\n</plist>');
  fs.writeFileSync(p, s); console.log('iOS: đã thêm mô tả quyền camera/ảnh và chế độ nền thông báo. Còn phải bật Push Notifications trong Xcode (xem README).');
}
if (target === 'android') patchAndroid(); else if (target === 'ios') patchIos(); else { console.error('Dùng: node scripts/patch-native.js android|ios'); process.exit(1); }
