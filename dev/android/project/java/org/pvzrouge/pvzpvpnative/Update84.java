package org.pvzrouge.pvzpvpnative;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.widget.Toast;
import java.io.*;
import java.math.BigInteger;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.Signature;
import java.security.spec.RSAPublicKeySpec;
import java.util.Arrays;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONObject;

public final class Update84 extends BroadcastReceiver {
    private static final byte[] EMPTY = new byte[0];
    private static byte[] text(String s) { return s.getBytes(StandardCharsets.UTF_8); }
    private static void check(boolean ok, String msg) throws IOException {
        if (!ok) throw new IOException(msg);
    }

    static byte[] request(Activity activity, String op, byte[] data) {
        try {
            byte[] value = perform(activity, op, data);
            byte[] response = new byte[value.length + 1];
            System.arraycopy(value, 0, response, 1, value.length);
            return response;
        } catch (Exception error) {
            String message = error.getMessage();
            if (message == null || message.length() > 128 || message.contains("://")) message = "安卓更新请求失败";
            byte[] response = text("!" + message);
            response[0] = 1;
            return response;
        }
    }

    private static byte[] perform(Activity a, String op, byte[] data) throws Exception {
        if ("hash".equals(op)) return MessageDigest.getInstance("SHA-256").digest(data);
        if ("verify".equals(op)) {
            check(data.length > 768, "签名数据不足");
            BigInteger modulus = new BigInteger(1, Arrays.copyOfRange(data, 0, 384));
            check(modulus.bitLength() == 3072, "更新公钥无效");
            Signature sig = Signature.getInstance("SHA256withRSA");
            sig.initVerify(KeyFactory.getInstance("RSA").generatePublic(
                new RSAPublicKeySpec(modulus, BigInteger.valueOf(65537))));
            sig.update(data, 768, data.length - 768);
            check(sig.verify(data, 384, 384), "更新签名无效");
            return EMPTY;
        }
        String arg = new String(data, StandardCharsets.UTF_8);
        if ("files".equals(op)) {
            JSONArray paths = new JSONArray(arg);
            MessageDigest hash = MessageDigest.getInstance("SHA-256");
            byte[] buffer = new byte[65536];
            for (int i=0; i<paths.length(); i++) {
                try (InputStream in = new FileInputStream(paths.getString(i))) {
                    int n;
                    while ((n=in.read(buffer)) != -1) hash.update(buffer,0,n);
                }
            }
            return hash.digest();
        }
        if ("fetch".equals(op)) return fetch(a, new JSONObject(arg));
        PackageManager pm = a.getPackageManager();
        PackageInfo self = pm.getPackageInfo(a.getPackageName(), 0);
        if ("self".equals(op)) {
            return text(new JSONObject().put("apk", a.getApplicationInfo().sourceDir)
                .put("split", self.splitNames != null && self.splitNames.length != 0)
                .put("code", code(self)).toString());
        }
        if ("install".equals(op)) {
            if (Build.VERSION.SDK_INT >= 26 && !pm.canRequestPackageInstalls()) {
                a.runOnUiThread(() -> {
                    try {
                        a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:" + a.getPackageName())));
                    } catch (RuntimeException e) {
                        Toast.makeText(a, "请在系统设置中允许本应用安装更新", Toast.LENGTH_LONG).show();
                    }
                });
                return text("请授权此来源后返回，再点安装");
            }
            install(a, new JSONObject(arg));
            return text("请在系统中确认安装。取消后可重试");
        }
        throw new IOException("未知更新请求");
    }

    private static byte[] fetch(Context ctx, JSONObject req) throws Exception {
        if (req.getBoolean("wifi")) {
            ConnectivityManager cm = (ConnectivityManager)ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkCapabilities caps = cm.getNetworkCapabilities(cm.getActiveNetwork());
            check(caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI), "仅 Wi-Fi 模式，等待连接");
        }
        URL url = new URL(req.getString("url"));
        int limit = req.getInt("limit");
        check(limit > 0 && limit <= 2097152, "更新响应上限无效");
        for (int i=0; i<4; ++i) {
            String host = url.getHost();
            check("https".equals(url.getProtocol()) && url.getUserInfo()==null &&
                (url.getPort()==-1 || url.getPort()==443) &&
                ("github.com".equals(host) || "release-assets.githubusercontent.com".equals(host)
                    || "objects.githubusercontent.com".equals(host)), "更新源不受信任");
            HttpsURLConnection c = (HttpsURLConnection)url.openConnection();
            try {
                c.setConnectTimeout(5000); c.setReadTimeout(6000);
                c.setRequestProperty("Accept-Encoding", "identity");
                c.setUseCaches(false); c.setInstanceFollowRedirects(false);
                int status = c.getResponseCode();
                if (status == 301 || status == 302 || status == 307 || status == 308) {
                    url = new URL(url, c.getHeaderField("Location"));
                    continue;
                }
                check(status==200, status==404 ? "当前构建没有可用的升级清单" : "更新站暂时不可用");
                try (InputStream in = c.getInputStream()) {
                    ByteArrayOutputStream out = new ByteArrayOutputStream();
                    byte[] buf = new byte[32768]; int n;
                    while ((n=in.read(buf))!=-1) {
                        check(out.size()+n<=limit, "更新响应过大");
                        out.write(buf,0,n);
                    }
                    return out.toByteArray();
                }
            } finally { c.disconnect(); }
        }
        throw new IOException("更新地址跳转过多");
    }

    private static long code(PackageInfo p) {
        return Build.VERSION.SDK_INT>=28 ? p.getLongVersionCode() : p.versionCode;
    }
    private static android.content.pm.Signature[] signers(PackageInfo p) {
        return Build.VERSION.SDK_INT>=28 ? p.signingInfo.getApkContentsSigners() : p.signatures;
    }
    private static void install(Activity a, JSONObject arg) throws Exception {
        File file = new File(arg.getString("path")).getCanonicalFile();
        File root = new File(a.getFilesDir(), "updates84/objects").getCanonicalFile();
        check(root.equals(file.getParentFile()) && file.getName().equals(arg.getString("sha")+".apk"), "安装路径无效");
        PackageManager pm = a.getPackageManager();
        int flags = Build.VERSION.SDK_INT>=28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
        PackageInfo installed = pm.getPackageInfo(a.getPackageName(), flags);
        PackageInfo next = pm.getPackageArchiveInfo(file.getPath(), flags);
        check(next!=null && installed.packageName.equals(next.packageName) &&
              code(next)>code(installed) && code(next)==arg.getLong("code") &&
              (installed.splitNames==null || installed.splitNames.length==0), "安装包不匹配，请使用原渠道更新");
        android.content.pm.Signature[] cert = signers(installed);
        check(cert!=null && cert.length>0 && Arrays.equals(cert,signers(next)), "APK 签名证书不匹配");
        try (java.util.zip.ZipFile zip = new java.util.zip.ZipFile(file)) {
            check(zip.getEntry("lib/arm64-v8a/libmain.so")!=null, "APK 架构不符");
        }
        PackageInstaller pi = pm.getPackageInstaller();
        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(installed.packageName);
        params.setSize(file.length());
        if (Build.VERSION.SDK_INT>=31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED);
        int id = pi.createSession(params);
        boolean submitted = false;
        try (PackageInstaller.Session session = pi.openSession(id)) {
            MessageDigest hash = MessageDigest.getInstance("SHA-256");
            try (InputStream in = new FileInputStream(file);
                 OutputStream out = session.openWrite("base.apk", 0, file.length())) {
                byte[] buf = new byte[65536]; int n;
                while ((n=in.read(buf))!=-1) { hash.update(buf,0,n);out.write(buf,0,n); }
                session.fsync(out);
            }
            String sha = String.format(java.util.Locale.ROOT,"%064x",new BigInteger(1,hash.digest()));
            check(sha.equals(arg.getString("sha")), "安装时 APK 校验失败");
            Intent status = new Intent(a, Update84.class).setAction(a.getPackageName()+".INSTALL_UPDATE");
            int opts = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT>=31) opts |= PendingIntent.FLAG_MUTABLE;
            PendingIntent callback = PendingIntent.getBroadcast(a,id,status,opts);
            session.commit(callback.getIntentSender());
            submitted=true;
        } finally {
            if (!submitted) pi.abandonSession(id);
        }
    }

    @Override public void onReceive(Context ctx, Intent intent) {
        int status=intent.getIntExtra(PackageInstaller.EXTRA_STATUS,PackageInstaller.STATUS_FAILURE);
        if (status==PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent ask = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            try {
                if (ask!=null) {ctx.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));return;}
            } catch (RuntimeException ignored) {}
        }
        String message = status==PackageInstaller.STATUS_SUCCESS ? "升级完成，请重新打开游戏" :
            status==PackageInstaller.STATUS_FAILURE_STORAGE ? "安装空间不足，已保留下载" : "没有完成安装，可回游戏重试";
        Toast.makeText(ctx,message,Toast.LENGTH_LONG).show();
    }
}
