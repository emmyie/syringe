// Writes what Ghidra found in the current program as one JSON file.
// Arguments: OUTPUT.json DECOMPILE_SECONDS [PROTOTYPES.json]
//@category Syringe
import com.google.gson.*;
import ghidra.app.decompiler.*;
import ghidra.app.util.headless.HeadlessScript;
import ghidra.framework.Application;
import ghidra.framework.options.Options;
import ghidra.program.model.address.*;
import ghidra.program.model.data.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.listing.Function.FunctionUpdateType;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class Export extends HeadlessScript {
	private long delta;
	private final Map<String, DataType> structs = new HashMap<>();
	private JsonObject protoTypes = new JsonObject();

	private long file(Address a) {
		return a.getOffset() - delta;
	}

	private Address at(long fileAddress) {
		return currentProgram.getAddressFactory().getDefaultAddressSpace().getAddress(fileAddress + delta);
	}

	private JsonArray ranges(AddressSetView set) {
		JsonArray out = new JsonArray();
		for (AddressRange r : set) {
			JsonArray pair = new JsonArray();
			pair.add(file(r.getMinAddress()));
			pair.add(file(r.getMaxAddress()) + 1);
			out.add(pair);
		}
		return out;
	}

	@Override
	public void run() throws Exception {
		String[] args = getScriptArgs();
		int seconds = Integer.parseInt(args[1]);
		Options info = currentProgram.getOptions(Program.PROGRAM_INFO);
		String original = info.getString("ELF Original Image Base", null);
		if (original != null) {
			delta = currentProgram.getImageBase().getOffset() - Long.decode(original);
		}

		JsonObject root = new JsonObject();
		root.addProperty("ghidra_version", Application.getApplicationVersion());
		root.addProperty("format", currentProgram.getExecutableFormat());
		root.addProperty("language", currentProgram.getLanguageID().toString());
		root.addProperty("compiler_spec", currentProgram.getCompilerSpec().getCompilerSpecID().toString());
		root.addProperty("load_offset", delta);
		JsonObject analyzers = new JsonObject();
		Options options = currentProgram.getOptions(Program.ANALYSIS_PROPERTIES);
		List<String> names = new ArrayList<>(options.getOptionNames());
		Collections.sort(names);
		for (String name : names) {
			analyzers.addProperty(name, options.getValueAsString(name));
		}
		root.add("analysis_options", analyzers);
		root.addProperty("analysis_timed_out", analysisTimeoutOccurred());

		if (args.length > 2) {
			root.add("prototypes_applied", applyPrototypes(args[2]));
		}

		JsonArray instructions = new JsonArray();
		JsonArray switches = new JsonArray();
		for (Instruction i : currentProgram.getListing().getInstructions(true)) {
			JsonArray one = new JsonArray();
			one.add(file(i.getAddress()));
			one.add(i.getLength());
			instructions.add(one);
			if (i.getFlowType().isJump() && i.getFlowType().isComputed()) {
				TreeSet<Long> targets = new TreeSet<>();
				for (Reference r : i.getReferencesFrom()) {
					if (r.getReferenceType().isFlow() && r.getToAddress().isMemoryAddress()) {
						targets.add(file(r.getToAddress()));
					}
				}
				JsonObject s = new JsonObject();
				s.addProperty("at", file(i.getAddress()));
				JsonArray t = new JsonArray();
				targets.forEach(t::add);
				s.add("targets", t);
				switches.add(s);
			}
		}

		DecompInterface decompiler = new DecompInterface();
		decompiler.setOptions(new DecompileOptions());
		if (!decompiler.openProgram(currentProgram)) {
			throw new IllegalStateException("decompiler: " + decompiler.getLastMessage());
		}
		JsonArray functions = new JsonArray();
		for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
			monitor.checkCancelled();
			JsonObject o = new JsonObject();
			Address entry = f.getEntryPoint();
			var block = currentProgram.getMemory().getBlock(entry);
			boolean artificial = block == null || block.getName().equals("EXTERNAL");
			o.addProperty("entry", file(entry));
			o.addProperty("name", f.getName());
			o.addProperty("section", block == null ? "" : block.getName());
			o.addProperty("thunk", f.isThunk());
			o.addProperty("external", artificial);
			o.add("ranges", ranges(f.getBody()));
			o.addProperty("noreturn", f.hasNoReturn());
			o.addProperty("prototype", f.getPrototypeString(true, true));
			o.addProperty("prototype_source", f.getSignatureSource().toString());
			if (!artificial) {
				DecompileResults r = decompiler.decompileFunction(f, seconds, monitor);
				if (r.decompileCompleted() && r.getDecompiledFunction() != null) {
					o.addProperty("c", r.getDecompiledFunction().getC());
				}
				else {
					String why = r.isTimedOut() ? "timed out" : r.getErrorMessage();
					o.addProperty("error", why == null || why.isBlank() ? "no result" : why.strip());
					// A failed decompiler process must not affect the next function. If the new one
					// cannot start either, that function fails with its own error.
					decompiler.closeProgram();
					decompiler.openProgram(currentProgram);
				}
			}
			functions.add(o);
		}
		decompiler.dispose();
		root.add("functions", functions);
		root.add("instructions", instructions);
		root.add("switches", switches);
		try (Writer w = Files.newBufferedWriter(Paths.get(args[0]), StandardCharsets.UTF_8)) {
			new GsonBuilder().disableHtmlEscaping().serializeNulls().create().toJson(root, w);
		}
	}

	private DataType type(String t) throws Exception {
		DataTypeManager dtm = currentProgram.getDataTypeManager();
		if (t.startsWith("ptr:")) {
			return new PointerDataType(type(t.substring(4)), dtm);
		}
		if (t.startsWith("array:")) {
			String[] p = t.split(":", 3);
			DataType element = type(p[2]);
			int count = Integer.parseInt(p[1]);
			// Without a size (a flexible array member) the field is left undefined.
			return count > 0 && element.getLength() > 0 ? new ArrayDataType(element, count, element.getLength(), dtm)
					: VoidDataType.dataType;
		}
		if (t.startsWith("struct:")) {
			return struct(t.substring(7));
		}
		switch (t) {
			case "void": return VoidDataType.dataType;
			case "bool": return BooleanDataType.dataType;
			case "char": return CharDataType.dataType;
			case "i8": return SignedCharDataType.dataType;
			case "u8": return UnsignedCharDataType.dataType;
			case "i16": return ShortDataType.dataType;
			case "u16": return UnsignedShortDataType.dataType;
			case "i32": return IntegerDataType.dataType;
			case "u32": return UnsignedIntegerDataType.dataType;
			case "i64": return LongLongDataType.dataType;
			case "u64": return UnsignedLongLongDataType.dataType;
			case "i128": return Integer16DataType.dataType;
			case "u128": return UnsignedInteger16DataType.dataType;
			case "f32": return FloatDataType.dataType;
			case "f64": return DoubleDataType.dataType;
			case "f80": return LongDoubleDataType.dataType;
			default: throw new IllegalArgumentException("unknown type " + t);
		}
	}

	private DataType struct(String name) throws Exception {
		DataType known = structs.get(name);
		if (known != null) {
			return known;
		}
		JsonObject s = protoTypes.getAsJsonObject(name);
		int size = s.get("size").getAsInt();
		boolean union = s.get("union").getAsBoolean();
		Composite made = union ? new UnionDataType(name) : new StructureDataType(name, size);
		structs.put(name, made); // before the fields, so that pointers to itself work
		for (JsonElement e : s.getAsJsonArray("fields")) {
			JsonObject field = e.getAsJsonObject();
			DataType d = type(field.get("type").getAsString());
			if (made instanceof Union u) {
				u.add(d);
			}
			else {
				int offset = field.get("offset").getAsInt();
				if (d.getLength() > 0 && offset + d.getLength() <= size) {
					((Structure) made).replaceAtOffset(offset, d, d.getLength(), null, null);
				}
			}
		}
		return made;
	}

	private JsonObject applyPrototypes(String path) throws Exception {
		JsonObject root = JsonParser.parseString(Files.readString(Paths.get(path))).getAsJsonObject();
		protoTypes = root.getAsJsonObject("structs");
		int applied = 0, created = 0, thunks = 0;
		JsonArray failed = new JsonArray();
		for (JsonElement e : root.getAsJsonArray("functions")) {
			JsonObject p = e.getAsJsonObject();
			long address = p.get("address").getAsLong();
			try {
				Address a = at(address);
				Function f = currentProgram.getFunctionManager().getFunctionAt(a);
				if (f == null) {
					disassemble(a);
					f = createFunction(a, null);
					if (f == null) {
						throw new IllegalStateException("no function can be created there");
					}
					created++;
				}
				if (f.isThunk()) {
					thunks++; // its signature belongs to the function it jumps to, which must keep its own
					continue;
				}
				List<Variable> params = new ArrayList<>();
				int n = 0;
				for (JsonElement q : p.getAsJsonArray("params")) {
					params.add(new ParameterImpl("param_" + (++n), type(q.getAsString()), currentProgram));
				}
				f.updateFunction(null, new ReturnParameterImpl(type(p.get("return").getAsString()), currentProgram),
					params, FunctionUpdateType.DYNAMIC_STORAGE_ALL_PARAMS, true, SourceType.IMPORTED);
				f.setVarArgs(p.get("variadic").getAsBoolean());
				if (p.get("noreturn").getAsBoolean()) {
					f.setNoReturn(true);
				}
				applied++;
			}
			catch (Exception x) {
				failed.add(address + ": " + x.getMessage());
			}
		}
		analyzeChanges(currentProgram);
		JsonObject out = new JsonObject();
		out.addProperty("applied", applied);
		out.addProperty("functions_created", created);
		out.addProperty("thunks_skipped", thunks);
		out.add("failed", failed);
		return out;
	}
}
