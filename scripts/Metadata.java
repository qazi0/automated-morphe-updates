import app.morphe.engine.patches.PatchBundleLoader;
import app.morphe.patcher.patch.FormFactor;
import app.morphe.patcher.patch.PatchBundleSignature;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

// Read actual bundle targets rather than guessing variants from release names.
class Metadata {
    static String json(Object value) {
        if (value == null) return "null";
        if (value instanceof Boolean || value instanceof Number) return value.toString();
        if (value instanceof Map<?, ?> map) {
            return "{" + String.join(",", map.entrySet().stream()
                .map(e -> json(e.getKey().toString()) + ":" + json(e.getValue())).toList()) + "}";
        }
        if (value instanceof Iterable<?> items) {
            var parts = new ArrayList<String>();
            items.forEach(item -> parts.add(json(item)));
            return "[" + String.join(",", parts) + "]";
        }
        var out = new StringBuilder("\"");
        for (char c : value.toString().toCharArray()) {
            if (c == '"' || c == '\\') out.append('\\').append(c);
            else if (c < 32) out.append(String.format("\\u%04x", (int)c));
            else out.append(c);
        }
        return out.append('"').toString();
    }
    public static void main(String[] args) throws Exception {
        var signer = PatchBundleSignature.INSTANCE.verify(new File(args[0]));
        if (!"g8Ys9leTu2yeixojeR35HrNkK6eOSLpA6nNIizRutqI=".equals(signer)) {
            throw new SecurityException("Official patch signing key changed or signature invalid");
        }
        var targets = new ArrayList<Object>();
        var names = new ArrayList<String>();
        var available = new ArrayList<String>();
        for (var patch : PatchBundleLoader.INSTANCE.loadFlat(List.of(new File(args[0])))) {
            if (patch.getCompatibility() == null) {
                if (patch.getName() != null) available.add(patch.getName());
                continue;
            }
            for (var compatibility : patch.getCompatibility()) {
                if (!"com.google.android.youtube".equals(compatibility.getPackageName())) continue;
                if (!compatibility.supports(FormFactor.MOBILE)) continue;
                available.add(patch.getName());
                if (!patch.getDefault()) continue;
                names.add(patch.getName());
                for (var target : compatibility.getTargets()) {
                    var row = new LinkedHashMap<String, Object>();
                    row.put("version", target.getVersion());
                    row.put("experimental", target.isExperimental());
                    row.put("min_sdk", target.getMinSdk());
                    row.put("version_codes", target.getVersionCodes());
                    row.put("signatures", compatibility.getSignatures());
                    targets.add(row);
                }
            }
        }
        var result = new LinkedHashMap<String, Object>();
        result.put("targets", targets);
        result.put("default_patches", names);
        result.put("available_patches", available);
        Files.writeString(Path.of(args[1]), json(result));
    }
}
