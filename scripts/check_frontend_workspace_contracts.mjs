import { access, readdir, readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, relative, resolve, sep } from "node:path";

const root = resolve(new URL("..", import.meta.url).pathname.slice(1));
const requireFromFrontend = createRequire(resolve(root, "frontend/package.json"));

const files = {
  app: resolve(root, "frontend/src/App.tsx"),
  workspaceShell: resolve(root, "frontend/src/workspace/WorkspaceShell.tsx"),
  workspaceController: resolve(root, "frontend/src/workspace/useWorkspaceController.ts"),
  workspaceLeftRail: resolve(root, "frontend/src/workspace/WorkspaceLeftRail.tsx"),
  workspaceTopChrome: resolve(root, "frontend/src/workspace/WorkspaceTopChrome.tsx"),
  workspaceCenter: resolve(root, "frontend/src/workspace/WorkspaceCenter.tsx"),
  workspaceRightRail: resolve(root, "frontend/src/workspace/WorkspaceRightRail.tsx"),
  workspaceOverlays: resolve(root, "frontend/src/workspace/WorkspaceOverlays.tsx"),
  mediaContent: resolve(root, "frontend/src/components/MediaWorkspaceContent.tsx"),
  copyWorkspace: resolve(root, "frontend/src/components/CopyVerifyWorkspace.tsx"),
  storageWorkspace: resolve(root, "frontend/src/features/storage/components/StorageManagementWorkspace.tsx"),
  videoLoupeView: resolve(root, "frontend/src/components/VideoLoupeView.tsx"),
  videoNativeHook: resolve(root, "frontend/src/components/video-loupe/useVideoNativePlayer.ts"),
  videoLutHook: resolve(root, "frontend/src/components/video-loupe/useVideoLutSelection.ts"),
  videoStage: resolve(root, "frontend/src/components/video-loupe/VideoLoupeStage.tsx"),
  videoControls: resolve(root, "frontend/src/components/video-loupe/VideoLoupeControls.tsx"),
  videoLutBar: resolve(root, "frontend/src/components/video-loupe/VideoLoupeLutBar.tsx"),
  imageLoupeAdjustments: resolve(root, "frontend/src/hooks/useImageLoupeAdjustments.ts"),
  imageLoupeAdjustmentModel: resolve(root, "frontend/src/hooks/imageLoupeAdjustmentModel.ts"),
};

const text = Object.fromEntries(
  await Promise.all(Object.entries(files).map(async ([key, path]) => [key, await readFile(path, "utf8")])),
);

const checks = [
  ["app remains startup shell", text.app.includes("useAppStartup") && text.app.includes("<WorkspaceShell") && !text.app.includes("MediaWorkspaceContainer")],
  ["workspace controller extracted", text.workspaceShell.includes("useWorkspaceController") && text.workspaceController.includes("useStorageManagement")],
  ["workspace chrome split", text.workspaceShell.includes("WorkspaceLeftRail") && text.workspaceShell.includes("WorkspaceRightRail") && text.workspaceShell.includes("WorkspaceCenter")],
  ["left rail wraps sidebar", text.workspaceLeftRail.includes("LeftSidebar") && text.workspaceLeftRail.includes("processVideoStage")],
  ["top chrome wraps toolbar", text.workspaceTopChrome.includes("TopBar") && text.workspaceTopChrome.includes("clearFilters")],
  ["right rail wraps inspector", text.workspaceRightRail.includes("InspectorPanel") && text.workspaceRightRail.includes("CopyLocationPanel")],
  ["overlays isolate dialogs", text.workspaceOverlays.includes("FilmstripPanel") && text.workspaceOverlays.includes("RootLocateDialog")],
  ["media content import", text.workspaceCenter.includes("MediaWorkspaceContent")],
  ["copy workspace import", text.workspaceCenter.includes("CopyVerifyWorkspace")],
  ["storage workspace import", text.workspaceCenter.includes("LazyStorageManagementWorkspace")],
  ["copy workspace branch", text.workspaceCenter.includes('workspaceModule === "copy"') && text.workspaceCenter.includes("<CopyVerifyWorkspace")],
  ["management workspace branch", text.workspaceCenter.includes('workspaceModule === "management"') && text.workspaceCenter.includes("<LazyStorageManagementWorkspace")],
  ["media workspace fallback", text.workspaceCenter.includes("<MediaWorkspaceContent") && text.workspaceCenter.includes("visibleAssets={library.visibleAssets}")],
  ["job progress reaches media status strip", text.mediaContent.includes("StatusStrip") && text.mediaContent.includes("activeJobs={activeJobs}")],
  ["copy verification workspace keeps job creation", text.copyWorkspace.includes("onCreateJob")],
  ["storage management workspace keeps execution", text.storageWorkspace.includes("onExecute")],
  ["video loupe composes extracted modules", text.videoLoupeView.includes("useVideoNativePlayer") && text.videoLoupeView.includes("useVideoLutSelection")],
  ["video loupe player hook owns native runtime", text.videoNativeHook.includes("nativePlayerOpen") && text.videoNativeHook.includes("nativePlayerSetBounds") && text.videoNativeHook.includes("nativePlayerStatus")],
  ["video loupe LUT hook owns LUT API", text.videoLutHook.includes("videoLutStatus") && text.videoLutHook.includes("setVideoLut") && text.videoLutHook.includes("sortedVideoLuts")],
  ["video loupe stage extracted", text.videoStage.includes("native-player-host") && text.videoStage.includes("<video")],
  ["video loupe timeline controls extracted", text.videoControls.includes("VideoLoupeTimeline") && text.videoControls.includes("video-transport-controls")],
  ["video loupe LUT controls extracted", text.videoLutBar.includes("video-loupe-options") && text.videoLutBar.includes("onTogglePreview")],
  ["image loupe adjustment model extracted", text.imageLoupeAdjustments.includes("imageLoupeAdjustmentModel") && text.imageLoupeAdjustmentModel.includes("normalizeClientAdjustments")],
  ["large app entry stays slim", text.app.length < 5000],
  ["video loupe entry stays slim", text.videoLoupeView.length < 5000],
];

const failures = checks.filter(([, passed]) => !passed).map(([name]) => name);
failures.push(...checkWorkspaceCapabilityBoundary());
failures.push(...(await checkImageClusterFeatureBoundary()));
failures.push(...(await checkJobsFeatureBoundary()));
failures.push(...(await checkStorageFeatureBoundary()));
if (failures.length) {
  for (const failure of failures) {
    console.error(`frontend workspace contract failed: ${failure}`);
  }
  process.exit(1);
}

console.log("frontend workspace contract check passed");

/**
 * Keep the workspace aggregate as a composition root rather than a growing bag
 * of unrelated fields. TypeScript's checker owns the shape assertions here so
 * aliases, formatting, and import style cannot bypass the boundary.
 */
function checkWorkspaceCapabilityBoundary() {
  const failures = [];
  let ts;
  try {
    ts = requireFromFrontend("typescript");
  } catch (error) {
    return [`cannot load frontend TypeScript compiler: ${error instanceof Error ? error.message : String(error)}`];
  }

  const frontendRoot = resolve(root, "frontend");
  const sourceRoot = resolve(frontendRoot, "src");
  const configPath = ts.findConfigFile(frontendRoot, ts.sys.fileExists, "tsconfig.json");
  if (!configPath) return ["cannot find frontend/tsconfig.json for workspace capability checks"];

  const config = ts.readConfigFile(configPath, ts.sys.readFile);
  if (config.error) {
    return [`cannot read frontend TypeScript config: ${formatTypeScriptDiagnostic(ts, config.error)}`];
  }
  const parsedConfig = ts.parseJsonConfigFileContent(config.config, ts.sys, dirname(configPath));
  if (parsedConfig.errors.length) {
    return parsedConfig.errors.map((error) => `invalid frontend TypeScript config: ${formatTypeScriptDiagnostic(ts, error)}`);
  }

  const program = ts.createProgram({ rootNames: parsedConfig.fileNames, options: parsedConfig.options });
  const checker = program.getTypeChecker();
  const controllerSource = getProgramSourceFile(program, files.workspaceController);
  if (!controllerSource) return [`TypeScript program does not include ${repoRelative(files.workspaceController)}`];

  const hookDeclaration = controllerSource.statements.find(
    (statement) => ts.isFunctionDeclaration(statement) && statement.name?.text === "useWorkspaceController",
  );
  if (!hookDeclaration?.name) {
    return [`${repoRelative(files.workspaceController)} must declare useWorkspaceController as a named function`];
  }
  const hookSignature = checker.getSignatureFromDeclaration(hookDeclaration);
  if (!hookSignature) {
    return [`cannot resolve the useWorkspaceController call signature in ${repoRelative(files.workspaceController)}`];
  }

  const controllerTypeDeclaration = controllerSource.statements.find(
    (statement) => ts.isTypeAliasDeclaration(statement) && statement.name.text === "WorkspaceController",
  );
  if (!controllerTypeDeclaration) {
    return [`${repoRelative(files.workspaceController)} must export the WorkspaceController type alias`];
  }
  const controllerType = checker.getTypeFromTypeNode(controllerTypeDeclaration.type);
  const hookReturnType = checker.getReturnTypeOfSignature(hookSignature);
  if (!typesAreEquivalent(checker, controllerType, hookReturnType)) {
    failures.push("WorkspaceController must describe the complete useWorkspaceController return type");
  }
  const aggregateControllerSymbol = canonicalSymbol(ts, checker, checker.getSymbolAtLocation(controllerTypeDeclaration.name));
  if (!aggregateControllerSymbol) {
    return [`cannot resolve the WorkspaceController symbol in ${repoRelative(files.workspaceController)}`];
  }
  const expectedKeys = ["layout", "navigation", "library", "jobs", "clusters", "storage", "copy", "overlays"];
  const actualKeys = checker.getPropertiesOfType(controllerType).map((property) => property.name);
  const missingKeys = expectedKeys.filter((key) => !actualKeys.includes(key));
  const extraKeys = actualKeys.filter((key) => !expectedKeys.includes(key));
  if (missingKeys.length) {
    failures.push(`WorkspaceController is missing capability groups: ${missingKeys.join(", ")}`);
  }
  if (extraKeys.length) {
    failures.push(`WorkspaceController exposes forbidden flat/top-level fields: ${extraKeys.sort().join(", ")}`);
  }
  if (checker.getIndexInfoOfType(controllerType, ts.IndexKind.String)) {
    failures.push("WorkspaceController must not expose a string index signature; its eight capability groups must be explicit");
  }

  const componentContracts = [
    [files.workspaceLeftRail, "WorkspaceLeftRail"],
    [files.workspaceTopChrome, "WorkspaceTopChrome"],
    [files.workspaceCenter, "WorkspaceCenter"],
    [files.workspaceRightRail, "WorkspaceRightRail"],
    [files.workspaceOverlays, "WorkspaceOverlays"],
    [resolve(sourceRoot, "workspace/right-rail/RightRailChrome.tsx"), "RightRailChrome"],
    [resolve(sourceRoot, "features/storage/lazyPresentation.tsx"), "LazyStorageManagementWorkspace"],
    [resolve(sourceRoot, "features/storage/lazyPresentation.tsx"), "LazyStorageSidebar"],
    [resolve(sourceRoot, "features/storage/lazyPresentation.tsx"), "LazyStorageRightRailSummary"],
  ];
  for (const [path, componentName] of componentContracts) {
    const source = getProgramSourceFile(program, path);
    if (!source) {
      failures.push(`TypeScript program does not include ${repoRelative(path)}`);
      continue;
    }

    const propsType = exportedComponentPropsType(ts, checker, source, componentName);
    if (!propsType) {
      failures.push(`${repoRelative(path)} must export a callable ${componentName} component with props`);
      continue;
    }
    if (checker.getPropertyOfType(propsType, "controller")) {
      failures.push(`${repoRelative(path)} ${componentName} props must receive capability slices, not a controller prop`);
    }
    if (typesAreEquivalent(checker, propsType, controllerType)) {
      failures.push(`${repoRelative(path)} ${componentName} props must not equal the full WorkspaceController type`);
    }
    for (const property of checker.getPropertiesOfType(propsType)) {
      const propertyType = checker.getTypeOfSymbolAtLocation(property, property.valueDeclaration ?? source);
      if (typesAreEquivalent(checker, propertyType, controllerType)) {
        failures.push(`${repoRelative(path)} ${componentName}.${property.name} must not receive the full WorkspaceController type`);
      }
    }
  }

  const canonicalHookSymbol = canonicalSymbol(ts, checker, checker.getSymbolAtLocation(hookDeclaration.name));
  if (!canonicalHookSymbol) {
    failures.push(`cannot resolve the useWorkspaceController symbol in ${repoRelative(files.workspaceController)}`);
    return failures;
  }
  for (const source of program.getSourceFiles()) {
    if (!isInside(source.fileName, sourceRoot) || !isTypeScriptSource(source.fileName) || isTestSource(source.fileName)) continue;
    if (!samePath(source.fileName, files.workspaceController) && !samePath(source.fileName, files.workspaceShell)) {
      failures.push(...checkAggregateControllerImports(ts, checker, source, aggregateControllerSymbol));
    }
    visit(source, (node) => {
      if (!ts.isCallExpression(node)) return;
      const calledSymbol = canonicalSymbol(ts, checker, checker.getSymbolAtLocation(node.expression));
      if (calledSymbol === canonicalHookSymbol && !samePath(source.fileName, files.workspaceShell)) {
        failures.push(`${repoRelative(source.fileName)} calls useWorkspaceController; only WorkspaceShell.tsx may call the aggregate hook`);
      }
    });
  }

  return failures;
}

function checkAggregateControllerImports(ts, checker, source, aggregateControllerSymbol) {
  const failures = [];
  for (const statement of source.statements) {
    if (!ts.isImportDeclaration(statement) || !ts.isStringLiteral(statement.moduleSpecifier)) continue;
    const importClause = statement.importClause;
    const defaultImportSymbol = importClause?.name ? checker.getSymbolAtLocation(importClause.name) : null;
    if (canonicalSymbol(ts, checker, defaultImportSymbol) === aggregateControllerSymbol) {
      failures.push(`${repoRelative(source.fileName)} must not import the aggregate WorkspaceController type`);
    }
    const bindings = importClause?.namedBindings;
    if (bindings && ts.isNamespaceImport(bindings)) {
      const moduleSymbol = checker.getSymbolAtLocation(statement.moduleSpecifier);
      const importsAggregate = moduleSymbol
        ? checker
            .getExportsOfModule(moduleSymbol)
            .some((symbol) => canonicalSymbol(ts, checker, symbol) === aggregateControllerSymbol)
        : false;
      if (importsAggregate) {
        failures.push(`${repoRelative(source.fileName)} must not namespace-import WorkspaceController; import explicit capability types`);
      }
      continue;
    }
    if (!bindings || !ts.isNamedImports(bindings)) continue;
    for (const element of bindings.elements) {
      const importedSymbol = canonicalSymbol(ts, checker, checker.getSymbolAtLocation(element.name));
      if (importedSymbol === aggregateControllerSymbol) {
        failures.push(`${repoRelative(source.fileName)} must not import the aggregate WorkspaceController type`);
      }
    }
  }
  return failures;
}

function exportedComponentPropsType(ts, checker, source, componentName) {
  const moduleSymbol = checker.getSymbolAtLocation(source);
  if (!moduleSymbol) return null;
  const componentSymbol = checker.getExportsOfModule(moduleSymbol).find((symbol) => symbol.name === componentName);
  if (!componentSymbol) return null;
  const declaration = componentSymbol.valueDeclaration ?? componentSymbol.declarations?.[0] ?? source;
  const componentType = checker.getTypeOfSymbolAtLocation(componentSymbol, declaration);
  const signature = checker.getSignaturesOfType(componentType, ts.SignatureKind.Call)[0];
  const propsSymbol = signature?.parameters[0];
  return propsSymbol ? checker.getTypeOfSymbolAtLocation(propsSymbol, declaration) : null;
}

function canonicalSymbol(ts, checker, symbol) {
  if (!symbol) return null;
  let canonical = symbol;
  while (canonical.flags & ts.SymbolFlags.Alias) {
    const target = checker.getAliasedSymbol(canonical);
    if (target === canonical) break;
    canonical = target;
  }
  return canonical;
}

function typesAreEquivalent(checker, left, right) {
  return checker.isTypeAssignableTo(left, right) && checker.isTypeAssignableTo(right, left);
}

function getProgramSourceFile(program, path) {
  return program.getSourceFiles().find((source) => samePath(source.fileName, path));
}

function samePath(left, right) {
  const normalize = (path) => {
    const normalized = resolve(path).replaceAll("\\", "/");
    return process.platform === "win32" ? normalized.toLowerCase() : normalized;
  };
  return normalize(left) === normalize(right);
}

function formatTypeScriptDiagnostic(ts, diagnostic) {
  return ts.flattenDiagnosticMessageText(diagnostic.messageText, " ");
}

function visit(node, callback) {
  callback(node);
  node.forEachChild((child) => visit(child, callback));
}

/**
 * Keep the image-cluster vertical slice from leaking back into the workspace
 * shell. These checks intentionally describe module boundaries rather than UI
 * behavior; Vitest and Playwright own the behavior contract.
 */
async function checkImageClusterFeatureBoundary() {
  const failures = [];
  const sourceRoot = resolve(root, "frontend/src");
  const featureRoot = resolve(sourceRoot, "features/image-clusters");
  const workspaceRoot = resolve(sourceRoot, "workspace");
  const rootApiModule = resolve(sourceRoot, "api");

  const legacyClusterStyles = [
    "styles/68-cluster-graph-base.css",
    "styles/69-cluster-dialog-responsive.css",
    "styles/69-cluster-map.css",
    "styles/69-cluster-right-rail.css",
    "styles/69-cluster-workbench.css",
  ];
  const legacyFiles = [
    "api/imageClusters.ts",
    "components/ClusterWorkbench.tsx",
    "components/ClusterGraphView.tsx",
    "workspace/right-rail/ClusterRightRailSummary.tsx",
    ...legacyClusterStyles,
  ];
  for (const legacyFile of legacyFiles) {
    if (await exists(resolve(sourceRoot, legacyFile))) {
      failures.push(`legacy image-cluster module still exists: frontend/src/${legacyFile}`);
    }
  }

  for (const [directory, pattern] of [
    [resolve(sourceRoot, "hooks"), /^useImageCluster.*\.tsx?$/],
    [resolve(sourceRoot, "utils"), /^imageCluster.*\.tsx?$/],
  ]) {
    for (const file of await listFiles(directory)) {
      const name = file.slice(file.lastIndexOf(sep) + 1);
      if (pattern.test(name)) {
        failures.push(`legacy image-cluster module still exists: ${repoRelative(file)}`);
      }
    }
  }

  const typesPath = resolve(sourceRoot, "types.ts");
  const typesText = await readFile(typesPath, "utf8");
  if (/\b(?:export\s+)?(?:type|interface|class|enum)\s+ImageCluster\w*/.test(typesText)) {
    failures.push("frontend/src/types.ts still defines ImageCluster* domain models");
  }

  const featureFiles = (await listFiles(featureRoot)).filter(isTypeScriptSource);
  if (!featureFiles.length) {
    failures.push("frontend/src/features/image-clusters has no TypeScript source files");
    return failures;
  }
  for (const file of featureFiles) {
    const fileText = await readFile(file, "utf8");
    for (const specifier of moduleSpecifiers(fileText)) {
      const target = resolveModuleSpecifier(file, specifier);
      const normalizedSpecifier = specifier.replaceAll("\\", "/");
      if (
        (target && isInside(target, workspaceRoot)) ||
        /(?:^|\/)workspace(?:\/|$)/.test(normalizedSpecifier) ||
        normalizedSpecifier.includes("useWorkspaceController")
      ) {
        failures.push(`${repoRelative(file)} depends on workspace module ${specifier}`);
      }
      if (
        target === rootApiModule ||
        (!specifier.startsWith(".") && /(?:^|\/)api$/.test(normalizedSpecifier))
      ) {
        failures.push(`${repoRelative(file)} imports the root API barrel ${specifier}`);
      }
    }
  }

  const apiPath = resolve(sourceRoot, "api.ts");
  const apiText = await readFile(apiPath, "utf8");
  const directFeatureApi = "./features/image-clusters/api";
  if (!new RegExp(`import\\s+\\{\\s*imageClustersApi\\s*\\}\\s+from\\s+[\"']${escapeRegExp(directFeatureApi)}[\"']`).test(apiText)) {
    failures.push("frontend/src/api.ts must import imageClustersApi directly from the feature API module");
  }
  if (!new RegExp(`export\\s+\\{\\s*imageClustersApi\\s*\\}\\s+from\\s+[\"']${escapeRegExp(directFeatureApi)}[\"']`).test(apiText)) {
    failures.push("frontend/src/api.ts must re-export imageClustersApi directly from the feature API module");
  }
  if (!apiText.includes("...imageClustersApi")) {
    failures.push("frontend/src/api.ts must compose imageClustersApi into the compatibility API object");
  }
  if (apiText.includes("/api/image-clusters") || apiText.includes("./api/imageClusters")) {
    failures.push("frontend/src/api.ts must delegate image-cluster endpoints to the vertical feature API");
  }

  const indexPath = resolve(featureRoot, "index.ts");
  const lazyPresentationPath = resolve(featureRoot, "lazyPresentation.tsx");
  const presentationPath = resolve(featureRoot, "presentation.ts");
  for (const requiredPath of [indexPath, lazyPresentationPath, presentationPath]) {
    if (!(await exists(requiredPath))) {
      failures.push(`missing image-cluster boundary module: ${repoRelative(requiredPath)}`);
    }
  }

  if (await exists(indexPath)) {
    const indexText = await readFile(indexPath, "utf8");
    const indexTargets = moduleSpecifiers(indexText).map((specifier) => ({
      specifier,
      target: resolveModuleSpecifier(indexPath, specifier),
    }));
    if (!indexTargets.some(({ target }) => target === withoutTypeScriptExtension(lazyPresentationPath))) {
      failures.push("image-cluster public index must expose the lazy presentation boundary");
    }
    for (const { specifier, target } of indexTargets) {
      if (target && (target === withoutTypeScriptExtension(presentationPath) || isInside(target, resolve(featureRoot, "components")))) {
        failures.push(`image-cluster public index statically exposes concrete presentation module ${specifier}`);
      }
    }
  }

  if (await exists(lazyPresentationPath)) {
    const lazyText = await readFile(lazyPresentationPath, "utf8");
    if (!/import\(\s*["']\.\/presentation["']\s*\)/.test(lazyText)) {
      failures.push("lazyPresentation.tsx must load presentation.ts through a dynamic import");
    }
    if (/\bfrom\s*["']\.\/presentation["']/.test(lazyText)) {
      failures.push("lazyPresentation.tsx must not statically import presentation.ts");
    }
  }

  const hostPaths = [
    resolve(sourceRoot, "components/MediaWorkspaceContent.tsx"),
    resolve(sourceRoot, "workspace/WorkspaceRightRail.tsx"),
    resolve(sourceRoot, "workspace/useWorkspaceController.ts"),
  ];
  for (const hostPath of hostPaths) {
    const hostText = await readFile(hostPath, "utf8");
    const hostUsesFeatureIndex = moduleSpecifiers(hostText).some((specifier) => {
      const target = resolveModuleSpecifier(hostPath, specifier);
      return target === featureRoot || target === resolve(featureRoot, "index");
    });
    if (!hostUsesFeatureIndex) {
      failures.push(`${repoRelative(hostPath)} must consume image-cluster UI through the feature public index`);
    }
  }

  const stylesPath = resolve(sourceRoot, "styles.css");
  const stylesText = await readFile(stylesPath, "utf8");
  const featureStyleImport = "./features/image-clusters/styles/index.css";
  const clusterStyleImports = cssImports(stylesText).filter((specifier) => specifier.includes("cluster"));
  if (clusterStyleImports.length !== 1 || clusterStyleImports[0] !== featureStyleImport) {
    failures.push("frontend/src/styles.css must consume cluster styles only through the feature style index");
  }
  for (const legacyStyle of legacyClusterStyles) {
    if (stylesText.includes(`./${legacyStyle}`)) {
      failures.push(`frontend/src/styles.css still imports legacy cluster stylesheet ./${legacyStyle}`);
    }
  }

  const featureStylesIndexPath = resolve(featureRoot, "styles/index.css");
  if (!(await exists(featureStylesIndexPath))) {
    failures.push(`missing image-cluster style boundary: ${repoRelative(featureStylesIndexPath)}`);
  } else {
    const featureStylesText = await readFile(featureStylesIndexPath, "utf8");
    const featureStyleImports = new Set(cssImports(featureStylesText));
    for (const legacyStyle of legacyClusterStyles) {
      const featureStyleImport = `./${legacyStyle.slice("styles/".length)}`;
      if (!featureStyleImports.has(featureStyleImport)) {
        failures.push(`${repoRelative(featureStylesIndexPath)} must aggregate ${featureStyleImport}`);
      }
    }
  }

  for (const file of (await listFiles(sourceRoot)).filter(isTypeScriptSource)) {
    if (isInside(file, featureRoot) || isTestSource(file)) continue;
    const fileText = await readFile(file, "utf8");
    for (const specifier of moduleSpecifiers(fileText)) {
      const target = resolveModuleSpecifier(file, specifier);
      if (target && (target === withoutTypeScriptExtension(presentationPath) || isInside(target, resolve(featureRoot, "components")))) {
        failures.push(`${repoRelative(file)} bypasses lazy image-cluster presentation with ${specifier}`);
      }
    }
  }

  return failures;
}

/**
 * Keep canonical job runtime code inside one vertical feature while preserving
 * the Workspace jobs capability as a host-level composition boundary.
 */
async function checkJobsFeatureBoundary() {
  const failures = [];
  const sourceRoot = resolve(root, "frontend/src");
  const featureRoot = resolve(sourceRoot, "features/jobs");
  const workspaceRoot = resolve(sourceRoot, "workspace");
  const rootApiModule = resolve(sourceRoot, "api");

  const requiredFeatureFiles = [
    "index.ts",
    "api.ts",
    "models.ts",
    "hooks/useJobs.ts",
    "utils/jobModel.ts",
    "utils/jobProgressViewModel.ts",
    "components/JobProgressPanel.tsx",
    "components/FailureWorkbench.tsx",
    "styles/index.css",
    "styles/55-job-progress.css",
    "styles/56-failure-workbench.css",
  ];
  for (const requiredFile of requiredFeatureFiles) {
    const path = resolve(featureRoot, requiredFile);
    if (!(await exists(path))) {
      failures.push(`missing jobs feature module: ${repoRelative(path)}`);
    }
  }

  const legacyFiles = [
    "api/jobs.ts",
    "hooks/useJobs.ts",
    "jobs/jobModel.ts",
    "jobs/jobProgressViewModel.ts",
    "components/JobProgressPanel.tsx",
    "components/FailureWorkbench.tsx",
    "styles/55-job-progress.css",
    "styles/56-failure-workbench.css",
  ];
  for (const legacyFile of legacyFiles) {
    if (await exists(resolve(sourceRoot, legacyFile))) {
      failures.push(`legacy jobs module still exists: frontend/src/${legacyFile}`);
    }
  }

  const typesPath = resolve(sourceRoot, "types.ts");
  const typesText = await readFile(typesPath, "utf8");
  const jobModelNames = [
    "CanonicalJobStatus",
    "CanonicalJob",
    "CanonicalJobItem",
    "JobFailureBucket",
    "JobFailureSummary",
    "JobRetryPlanPreview",
  ];
  for (const modelName of jobModelNames) {
    const declaration = new RegExp(
      `\\b(?:export\\s+)?(?:type|interface|class|enum)\\s+${escapeRegExp(modelName)}\\b`,
    );
    if (declaration.test(typesText)) {
      failures.push(`frontend/src/types.ts still defines jobs domain model ${modelName}`);
    }
  }

  const featureFiles = (await listFiles(featureRoot)).filter(isTypeScriptSource);
  for (const file of featureFiles) {
    const fileText = await readFile(file, "utf8");
    for (const specifier of moduleSpecifiers(fileText)) {
      const target = resolveModuleSpecifier(file, specifier);
      const normalizedSpecifier = specifier.replaceAll("\\", "/");
      if (
        (target && isInside(target, workspaceRoot)) ||
        /(?:^|\/)workspace(?:\/|$)/.test(normalizedSpecifier) ||
        normalizedSpecifier.includes("useWorkspaceController")
      ) {
        failures.push(`${repoRelative(file)} depends on workspace module ${specifier}`);
      }
      if (
        target === rootApiModule ||
        (!specifier.startsWith(".") && /(?:^|\/)api$/.test(normalizedSpecifier))
      ) {
        failures.push(`${repoRelative(file)} imports the root API barrel ${specifier}`);
      }
    }
  }

  const featureIndexModule = resolve(featureRoot, "index");
  const featureApiModule = resolve(featureRoot, "api");
  for (const file of (await listFiles(sourceRoot)).filter(isTypeScriptSource)) {
    if (isInside(file, featureRoot) || isTestSource(file)) continue;
    const fileText = await readFile(file, "utf8");
    for (const specifier of moduleSpecifiers(fileText)) {
      const target = resolveModuleSpecifier(file, specifier);
      if (
        target &&
        isInside(target, featureRoot) &&
        target !== featureRoot &&
        target !== featureIndexModule &&
        target !== featureApiModule
      ) {
        failures.push(`${repoRelative(file)} bypasses the jobs public/API boundary with ${specifier}`);
      }
    }
  }

  const apiPath = resolve(sourceRoot, "api.ts");
  const apiText = await readFile(apiPath, "utf8");
  const directFeatureApi = "./features/jobs/api";
  if (!new RegExp(`import\\s+\\{\\s*jobsApi\\s*\\}\\s+from\\s+[\"']${escapeRegExp(directFeatureApi)}[\"']`).test(apiText)) {
    failures.push("frontend/src/api.ts must import jobsApi directly from the jobs feature API module");
  }
  if (!new RegExp(`export\\s+\\{\\s*jobsApi\\s*\\}\\s+from\\s+[\"']${escapeRegExp(directFeatureApi)}[\"']`).test(apiText)) {
    failures.push("frontend/src/api.ts must re-export jobsApi directly from the jobs feature API module");
  }
  if (!apiText.includes("...jobsApi")) {
    failures.push("frontend/src/api.ts must compose jobsApi into the compatibility API object");
  }
  if (apiText.includes("./api/jobs")) {
    failures.push("frontend/src/api.ts must not reference the retired api/jobs module");
  }

  const stylesPath = resolve(sourceRoot, "styles.css");
  const stylesText = await readFile(stylesPath, "utf8");
  const stylesImports = cssImports(stylesText);
  const featureStyleImport = "./features/jobs/styles/index.css";
  const migratedStyleImports = stylesImports.filter(
    (specifier) =>
      specifier === featureStyleImport ||
      /(?:^|\/)(?:55-job-progress|56-failure-workbench)\.css$/.test(specifier),
  );
  if (migratedStyleImports.length !== 1 || migratedStyleImports[0] !== featureStyleImport) {
    failures.push("frontend/src/styles.css must consume migrated jobs styles only through the feature style index");
  }
  if (!stylesImports.includes("./styles/52-status-jobs.css")) {
    failures.push("frontend/src/styles.css must keep the shared status-strip stylesheet outside the jobs feature");
  }

  const featureStylesIndexPath = resolve(featureRoot, "styles/index.css");
  if (await exists(featureStylesIndexPath)) {
    const featureStyleImports = new Set(cssImports(await readFile(featureStylesIndexPath, "utf8")));
    for (const requiredStyle of ["./55-job-progress.css", "./56-failure-workbench.css"]) {
      if (!featureStyleImports.has(requiredStyle)) {
        failures.push(`${repoRelative(featureStylesIndexPath)} must aggregate ${requiredStyle}`);
      }
    }
    if (
      [...featureStyleImports].some((specifier) =>
        /(?:^|\/)52-status-jobs\.css$/.test(specifier.replaceAll("\\", "/")),
      )
    ) {
      failures.push(`${repoRelative(featureStylesIndexPath)} must not own the shared status-strip stylesheet`);
    }
  }

  return failures;
}

/**
 * Keep storage, diagnostics, archive-package management, and the video-proxy
 * cache warning behind one vertical feature boundary. The workspace remains
 * the composition root; concrete storage presentation is loaded only through
 * the feature's cached lazy boundary.
 */
async function checkStorageFeatureBoundary() {
  const failures = [];
  const sourceRoot = resolve(root, "frontend/src");
  const featureRoot = resolve(sourceRoot, "features/storage");
  const workspaceRoot = resolve(sourceRoot, "workspace");
  const rootApiModule = resolve(sourceRoot, "api");
  const rootTypesModule = resolve(sourceRoot, "types");

  const requiredFeatureFiles = [
    "index.ts",
    "models.ts",
    "api/diagnostics.ts",
    "api/storage.ts",
    "hooks/useStorageManagement.ts",
    "hooks/useVideoProxyCacheWarning.ts",
    "presentation.ts",
    "presentationContracts.ts",
    "lazyPresentation.tsx",
    "components/StorageManagementWorkspace.tsx",
    "components/StorageRightRailSummary.tsx",
    "components/StorageSidebar.tsx",
    "components/VideoProxyCacheWarning.tsx",
    "components/management/DiagnosticChecksPanel.tsx",
    "components/management/DiagnosticsTab.tsx",
    "components/management/ExportTab.tsx",
    "components/management/PlanManagementPanels.tsx",
    "components/management/StorageOverview.tsx",
    "components/management/planManagementFormatting.ts",
    "components/management/statusLabels.ts",
    "styles/index.css",
    "styles/30-storage-base.css",
    "styles/31-storage-diagnostics.css",
    "styles/32-storage-plans.css",
    "styles/33-storage-presentation-loading.css",
    "styles/63-storage-overlay.css",
  ];
  for (const requiredFile of requiredFeatureFiles) {
    const path = resolve(featureRoot, requiredFile);
    if (!(await exists(path))) {
      failures.push(`missing storage feature module: ${repoRelative(path)}`);
    }
  }

  const legacyFiles = [
    "api/diagnostics.ts",
    "api/storage.ts",
    "hooks/useStorageManagement.ts",
    "hooks/useVideoProxyCacheWarning.ts",
    "components/StorageManagementWorkspace.tsx",
    "components/VideoProxyCacheWarning.tsx",
    "components/sidebar/StorageSidebar.tsx",
    "components/storage-management/DiagnosticChecksPanel.tsx",
    "components/storage-management/DiagnosticsTab.tsx",
    "components/storage-management/ExportTab.tsx",
    "components/storage-management/PlanManagementPanels.tsx",
    "components/storage-management/StorageOverview.tsx",
    "components/storage-management/planManagementFormatting.ts",
    "components/storage-management/statusLabels.ts",
    "workspace/right-rail/StorageRightRailSummary.tsx",
    "styles/30-copy-storage-base.css",
    "styles/31-storage-diagnostics.css",
    "styles/32-copy-import-preflight.css",
    "__tests__/StoragePanel.test.tsx",
    "__tests__/StorageSidebar.test.tsx",
    "__tests__/VideoProxyCacheWarning.test.tsx",
  ];
  for (const legacyFile of legacyFiles) {
    if (await exists(resolve(sourceRoot, legacyFile))) {
      failures.push(`legacy storage module still exists: frontend/src/${legacyFile}`);
    }
  }

  const storageModelNames = [
    "StorageHealth",
    "StorageSummary",
    "StorageReconcile",
    "StorageMaintenance",
    "CleanupPlan",
    "CleanupPlanTypeBreakdown",
    "CleanupPlanGroup",
    "SevenZipStatus",
    "ArchivePackageContent",
    "ArchivePackagePlan",
    "ArchivePackageRestorePreflight",
    "DiagnosticStatus",
    "DiagnosticCheck",
    "DiagnosticAction",
    "DiagnosticReport",
    "DiagnosticActionPlan",
    "DiagnosticReportSaveResult",
  ];
  const modelsPath = resolve(featureRoot, "models.ts");
  const modelsText = (await exists(modelsPath)) ? await readFile(modelsPath, "utf8") : "";
  const typesPath = resolve(sourceRoot, "types.ts");
  const typesText = await readFile(typesPath, "utf8");
  for (const modelName of storageModelNames) {
    const declaration = new RegExp(
      `\\b(?:export\\s+)?(?:type|interface|class|enum)\\s+${escapeRegExp(modelName)}\\b`,
      "g",
    );
    const ownerDeclarations = [...modelsText.matchAll(declaration)].length;
    if (ownerDeclarations !== 1) {
      failures.push(`frontend/src/features/storage/models.ts must define ${modelName} exactly once; found ${ownerDeclarations}`);
    }
    declaration.lastIndex = 0;
    if (declaration.test(typesText)) {
      failures.push(`frontend/src/types.ts still defines storage domain model ${modelName}`);
    }
  }
  if (
    moduleSpecifiers(modelsText).some((specifier) => resolveModuleSpecifier(modelsPath, specifier) === rootTypesModule)
  ) {
    failures.push("storage models must not import their former owner frontend/src/types.ts");
  }
  if (
    moduleSpecifiers(typesText).some((specifier) => {
      const target = resolveModuleSpecifier(typesPath, specifier);
      return target && isInside(target, featureRoot);
    })
  ) {
    failures.push("frontend/src/types.ts must not reverse-re-export storage feature models");
  }

  const featureFiles = (await listFiles(featureRoot)).filter(isTypeScriptSource);
  if (!featureFiles.length) {
    failures.push("frontend/src/features/storage has no TypeScript source files");
    return failures;
  }
  for (const file of featureFiles) {
    const fileText = await readFile(file, "utf8");
    for (const specifier of moduleSpecifiers(fileText)) {
      const target = resolveModuleSpecifier(file, specifier);
      const normalizedSpecifier = specifier.replaceAll("\\", "/");
      if (
        (target && isInside(target, workspaceRoot)) ||
        /(?:^|\/)workspace(?:\/|$)/.test(normalizedSpecifier) ||
        normalizedSpecifier.includes("useWorkspaceController")
      ) {
        failures.push(`${repoRelative(file)} depends on workspace module ${specifier}`);
      }
      if (
        target === rootApiModule ||
        (!specifier.startsWith(".") && /(?:^|\/)api$/.test(normalizedSpecifier))
      ) {
        failures.push(`${repoRelative(file)} imports the root API barrel ${specifier}`);
      }
    }
  }

  const featureIndexModule = resolve(featureRoot, "index");
  const featureApiModules = new Set([
    resolve(featureRoot, "api/diagnostics"),
    resolve(featureRoot, "api/storage"),
  ]);
  for (const file of (await listFiles(sourceRoot)).filter(isTypeScriptSource)) {
    if (isInside(file, featureRoot) || isTestSource(file)) continue;
    const fileText = await readFile(file, "utf8");
    for (const specifier of moduleSpecifiers(fileText)) {
      const target = resolveModuleSpecifier(file, specifier);
      if (
        target &&
        isInside(target, featureRoot) &&
        target !== featureRoot &&
        target !== featureIndexModule &&
        !featureApiModules.has(target)
      ) {
        failures.push(`${repoRelative(file)} bypasses the storage public/API boundary with ${specifier}`);
      }
    }
  }

  const apiPath = resolve(sourceRoot, "api.ts");
  const apiText = await readFile(apiPath, "utf8");
  for (const [apiName, directFeatureApi] of [
    ["diagnosticsApi", "./features/storage/api/diagnostics"],
    ["storageApi", "./features/storage/api/storage"],
  ]) {
    if (!new RegExp(`import\\s+\\{\\s*${apiName}\\s*\\}\\s+from\\s+[\"']${escapeRegExp(directFeatureApi)}[\"']`).test(apiText)) {
      failures.push(`frontend/src/api.ts must import ${apiName} directly from ${directFeatureApi}`);
    }
    if (!new RegExp(`export\\s+\\{\\s*${apiName}\\s*\\}\\s+from\\s+[\"']${escapeRegExp(directFeatureApi)}[\"']`).test(apiText)) {
      failures.push(`frontend/src/api.ts must re-export ${apiName} directly from ${directFeatureApi}`);
    }
    if (!apiText.includes(`...${apiName}`)) {
      failures.push(`frontend/src/api.ts must compose ${apiName} into the compatibility API object`);
    }
  }
  for (const retiredApi of ["./api/diagnostics", "./api/storage"]) {
    if (apiText.includes(retiredApi)) {
      failures.push(`frontend/src/api.ts must not reference retired storage API module ${retiredApi}`);
    }
  }

  const indexPath = resolve(featureRoot, "index.ts");
  const lazyPresentationPath = resolve(featureRoot, "lazyPresentation.tsx");
  const presentationPath = resolve(featureRoot, "presentation.ts");
  const componentsRoot = resolve(featureRoot, "components");
  const eagerWarningComponent = resolve(componentsRoot, "VideoProxyCacheWarning");
  for (const requiredPath of [indexPath, lazyPresentationPath, presentationPath]) {
    if (!(await exists(requiredPath))) {
      failures.push(`missing storage boundary module: ${repoRelative(requiredPath)}`);
    }
  }

  if (await exists(indexPath)) {
    const indexText = await readFile(indexPath, "utf8");
    const indexTargets = moduleSpecifiers(indexText).map((specifier) => ({
      specifier,
      target: resolveModuleSpecifier(indexPath, specifier),
    }));
    if (!indexTargets.some(({ target }) => target === withoutTypeScriptExtension(lazyPresentationPath))) {
      failures.push("storage public index must expose the lazy presentation boundary");
    }
    for (const lazyExport of ["LazyStorageManagementWorkspace", "LazyStorageSidebar", "LazyStorageRightRailSummary"]) {
      if (!indexText.includes(lazyExport)) {
        failures.push(`storage public index must export ${lazyExport}`);
      }
    }
    for (const publicApi of ["diagnosticsApi", "storageApi"]) {
      if (!indexText.includes(publicApi)) {
        failures.push(`storage public index must export ${publicApi}`);
      }
    }
    for (const { specifier, target } of indexTargets) {
      if (
        target &&
        (target === withoutTypeScriptExtension(presentationPath) ||
          (isInside(target, componentsRoot) && target !== eagerWarningComponent))
      ) {
        failures.push(`storage public index statically exposes concrete presentation module ${specifier}`);
      }
    }
  }

  if (await exists(lazyPresentationPath)) {
    const lazyText = await readFile(lazyPresentationPath, "utf8");
    const dynamicPresentationImports = [
      ...lazyText.matchAll(/\bimport\s*\(\s*["']\.\/presentation["']\s*\)/g),
    ];
    const allDynamicImports = [...lazyText.matchAll(/\bimport\s*\(/g)];
    if (dynamicPresentationImports.length !== 1) {
      failures.push(`storage lazyPresentation.tsx must contain exactly one dynamic presentation import; found ${dynamicPresentationImports.length}`);
    }
    if (allDynamicImports.length !== 1) {
      failures.push(`storage lazyPresentation.tsx must contain exactly one dynamic import in total; found ${allDynamicImports.length}`);
    }
    for (const specifier of staticModuleSpecifiers(lazyText)) {
      const target = resolveModuleSpecifier(lazyPresentationPath, specifier);
      if (
        target === withoutTypeScriptExtension(presentationPath) ||
        (target && isInside(target, componentsRoot))
      ) {
        failures.push(`storage lazyPresentation.tsx statically imports concrete presentation module ${specifier}`);
      }
    }
    const cachedPromiseDeclarations = [
      ...lazyText.matchAll(/\blet\s+\w+\s*:\s*Promise<[^;\n]+>\s*\|\s*null\s*=\s*null\s*;/g),
    ];
    if (cachedPromiseDeclarations.length !== 1) {
      failures.push(`storage lazyPresentation.tsx must own exactly one cached Promise; found ${cachedPromiseDeclarations.length}`);
    }
    if (!/\?\?=\s*import\s*\(\s*["']\.\/presentation["']\s*\)/.test(lazyText)) {
      failures.push("storage lazyPresentation.tsx must cache its presentation import with ??=");
    }
  }

  if (await exists(presentationPath)) {
    const presentationText = await readFile(presentationPath, "utf8");
    const exportPattern = /\bexport\s*\{\s*([A-Za-z_$][A-Za-z0-9_$]*)\s*\}\s*from\s*["']([^"']+)["']\s*;?/g;
    const presentationExports = [...presentationText.matchAll(exportPattern)].map((match) => [match[1], match[2]]);
    const expectedPresentationExports = new Map([
      ["StorageManagementWorkspace", "./components/StorageManagementWorkspace"],
      ["StorageRightRailSummary", "./components/StorageRightRailSummary"],
      ["StorageSidebar", "./components/StorageSidebar"],
    ]);
    const unexpectedText = presentationText.replace(exportPattern, "").trim();
    if (
      unexpectedText ||
      presentationExports.length !== expectedPresentationExports.size ||
      presentationExports.some(([name, specifier]) => expectedPresentationExports.get(name) !== specifier)
    ) {
      failures.push("storage presentation.ts must export exactly the three managed presentation surfaces");
    }
  }

  for (const file of featureFiles) {
    if (file === lazyPresentationPath || isTestSource(file)) continue;
    const fileText = await readFile(file, "utf8");
    if (/\bimport\s*\(/.test(fileText)) {
      failures.push(`${repoRelative(file)} adds a second storage dynamic-import boundary`);
    }
    for (const specifier of moduleSpecifiers(fileText)) {
      if (resolveModuleSpecifier(file, specifier) === withoutTypeScriptExtension(presentationPath)) {
        failures.push(`${repoRelative(file)} statically bypasses the storage lazy presentation boundary with ${specifier}`);
      }
    }
  }

  const hostExpectations = [
    [resolve(sourceRoot, "workspace/WorkspaceCenter.tsx"), ["LazyStorageManagementWorkspace"]],
    [resolve(sourceRoot, "workspace/WorkspaceLeftRail.tsx"), ["LazyStorageSidebar"]],
    [resolve(sourceRoot, "workspace/WorkspaceRightRail.tsx"), ["LazyStorageRightRailSummary"]],
    [resolve(sourceRoot, "workspace/WorkspaceOverlays.tsx"), ["VideoProxyCacheWarning"]],
    [resolve(sourceRoot, "workspace/useWorkspaceController.ts"), ["useStorageManagement", "useVideoProxyCacheWarning"]],
  ];
  for (const [hostPath, expectedSymbols] of hostExpectations) {
    const hostText = await readFile(hostPath, "utf8");
    const hostUsesFeatureIndex = moduleSpecifiers(hostText).some((specifier) => {
      const target = resolveModuleSpecifier(hostPath, specifier);
      return target === featureRoot || target === featureIndexModule;
    });
    if (!hostUsesFeatureIndex) {
      failures.push(`${repoRelative(hostPath)} must consume storage UI/runtime through the feature public index`);
    }
    for (const expectedSymbol of expectedSymbols) {
      if (!hostText.includes(expectedSymbol)) {
        failures.push(`${repoRelative(hostPath)} must consume ${expectedSymbol} from the storage feature`);
      }
    }
  }

  const stylesPath = resolve(sourceRoot, "styles.css");
  const stylesText = await readFile(stylesPath, "utf8");
  const stylesImports = cssImports(stylesText);
  const featureStyleImport = "./features/storage/styles/index.css";
  const storageBoundaryImports = stylesImports.filter(
    (specifier) => {
      const normalized = specifier.replaceAll("\\", "/");
      return (
        normalized === featureStyleImport ||
        /(?:^|\/)features\/storage\/styles\//.test(normalized) ||
        /(?:^|\/)(?:30-copy-storage-base|31-storage-diagnostics|32-copy-import-preflight)\.css$/.test(normalized)
      );
    },
  );
  if (storageBoundaryImports.length !== 1 || storageBoundaryImports[0] !== featureStyleImport) {
    failures.push("frontend/src/styles.css must consume storage styles only through the feature style index");
  }

  const featureStylesIndexPath = resolve(featureRoot, "styles/index.css");
  if (!(await exists(featureStylesIndexPath))) {
    failures.push(`missing storage style boundary: ${repoRelative(featureStylesIndexPath)}`);
  } else {
    const featureStyleImports = new Set(cssImports(await readFile(featureStylesIndexPath, "utf8")));
    for (const requiredStyle of [
      "./30-storage-base.css",
      "./31-storage-diagnostics.css",
      "./32-storage-plans.css",
      "./33-storage-presentation-loading.css",
      "./63-storage-overlay.css",
    ]) {
      if (!featureStyleImports.has(requiredStyle)) {
        failures.push(`${repoRelative(featureStylesIndexPath)} must aggregate ${requiredStyle}`);
      }
    }
  }

  const storageOwnedSelector =
    /\.(?:storage-|cleanup-|diagnostics-|diagnostic-(?!error\b)|plan-|model-cache-|maintenance-|archive-export-|video-proxy-cache-warning)/;
  for (const file of (await listFiles(sourceRoot)).filter((path) => path.endsWith(".css"))) {
    if (isInside(file, resolve(featureRoot, "styles"))) continue;
    const fileText = await readFile(file, "utf8");
    if (storageOwnedSelector.test(fileText)) {
      failures.push(`${repoRelative(file)} owns a storage-prefixed selector outside features/storage/styles`);
    }
  }

  return failures;
}

async function exists(path) {
  try {
    await access(path);
    return true;
  } catch {
    return false;
  }
}

async function listFiles(directory) {
  if (!(await exists(directory))) return [];
  const files = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...(await listFiles(path)));
    } else {
      files.push(path);
    }
  }
  return files;
}

function isTypeScriptSource(path) {
  return /\.tsx?$/.test(path) && !path.endsWith(".d.ts");
}

function isTestSource(path) {
  return path.includes(`${sep}__tests__${sep}`) || /\.test\.tsx?$/.test(path);
}

function moduleSpecifiers(source) {
  const specifiers = new Set();
  for (const pattern of [
    /\bfrom\s*["']([^"']+)["']/g,
    /\bimport\s*["']([^"']+)["']/g,
    /\bimport\s*\(\s*["']([^"']+)["']\s*\)/g,
  ]) {
    for (const match of source.matchAll(pattern)) {
      specifiers.add(match[1]);
    }
  }
  return [...specifiers];
}

function staticModuleSpecifiers(source) {
  const specifiers = new Set();
  for (const pattern of [/\bfrom\s*["']([^"']+)["']/g, /\bimport\s*["']([^"']+)["']/g]) {
    for (const match of source.matchAll(pattern)) {
      specifiers.add(match[1]);
    }
  }
  return [...specifiers];
}

function cssImports(source) {
  return [...source.matchAll(/@import\s+["']([^"']+)["']/g)].map((match) => match[1]);
}

function resolveModuleSpecifier(importer, specifier) {
  if (!specifier.startsWith(".")) return null;
  return withoutTypeScriptExtension(resolve(dirname(importer), specifier));
}

function withoutTypeScriptExtension(path) {
  return path.replace(/\.(?:tsx?|jsx?)$/, "");
}

function isInside(path, directory) {
  return path === directory || path.startsWith(`${directory}${sep}`);
}

function repoRelative(path) {
  return relative(root, path).replaceAll("\\", "/");
}

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
