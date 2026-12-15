// SPDX-License-Identifier: Apache-2.0
import com.fasterxml.jackson.databind.JavaType;
import com.fasterxml.jackson.databind.JsonSerializer;
import com.fasterxml.jackson.databind.annotation.JsonSerialize;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.fasterxml.jackson.databind.ObjectMapper;
import dev.jcputney.elearning.parser.api.ParseResult;
import dev.jcputney.elearning.parser.output.metadata.aicc.AiccMetadata;
import dev.jcputney.elearning.parser.output.metadata.cmi5.Cmi5Metadata;
import dev.jcputney.elearning.parser.output.metadata.scorm12.Scorm12Metadata;
import dev.jcputney.elearning.parser.output.metadata.scorm2004.Scorm2004Metadata;
import dev.jcputney.elearning.parser.output.metadata.xapi.XapiMetadata;
import java.util.Map;
import java.util.TreeMap;

/** Discover Jackson's serialization graph, including properties absent from every fixture. */
public final class Inventory {
  private static final ObjectMapper JSON = new ObjectMapper().registerModule(new JavaTimeModule());
  private static final Map<String, Map<String, String>> TYPES = new TreeMap<>();

  private static final Map<String, Object> DEFAULTS = new TreeMap<>();

  private static String visit(JavaType type) {
    if (type.isContainerType()) {
      return (type.isMapLikeType() ? "{}" : "[]") + visit(type.getContentType());
    }
    Class<?> raw = type.getRawClass();
    String name = raw.getName();
    if (raw.isEnum() || !name.startsWith("dev.jcputney.elearning.parser.")) {
      return raw.getSimpleName();
    }
    String id = name.substring("dev.jcputney.elearning.parser.".length());
    if (!TYPES.containsKey(id)) {
      var fields = new TreeMap<String, String>();
      TYPES.put(id, fields);
      var bean = JSON.getSerializationConfig().introspect(type);
      if (bean.findJsonValueAccessor() != null) {
        TYPES.remove(id);
        return raw.getSimpleName();
      }
      for (var property : bean.findProperties()) {
        if (property.couldSerialize()) {
          var serializer = property.getAccessor().getAnnotation(JsonSerialize.class);
          if (raw == ParseResult.class && property.getName().equals("metadata")) {
            fields.put("metadata", "@metadata"); // Dispatch to the concrete root by moduleType.
          } else if (serializer != null && serializer.using() != JsonSerializer.None.class) {
            fields.put(property.getName(), "@" + serializer.using().getSimpleName());
          } else {
            fields.put(property.getName(), visit(property.getPrimaryType()));
          }
        }
      }
    }
    return id;
  }

  public static void main(String[] args) throws Exception {
    var roots = new TreeMap<String, String>();
    var classes = Map.of("SCORM_12", Scorm12Metadata.class,
        "SCORM_2004", Scorm2004Metadata.class, "AICC", AiccMetadata.class,
        "CMI5", Cmi5Metadata.class, "XAPI", XapiMetadata.class);
    for (var entry : classes.entrySet()) {
      roots.put(entry.getKey(), visit(JSON.constructType(entry.getValue())));
    }
    String envelope = visit(JSON.constructType(ParseResult.class));
    for (var id : TYPES.keySet()) {
      var type = Class.forName("dev.jcputney.elearning.parser." + id);
      try {
        DEFAULTS.put(id, JSON.valueToTree(type.getConstructor().newInstance()));
      } catch (NoSuchMethodException ex) {
        // Immutable records have no empty instance.
      }
    }
    System.out.println(JSON.writeValueAsString(Map.of(
        "defaults", DEFAULTS, "roots", roots, "types", TYPES, "envelope", envelope)));
  }
}
