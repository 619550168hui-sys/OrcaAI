using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using UnityEditor;
using UnityEngine;

namespace ReQa.Automation
{
    [Serializable]
    public sealed class ReQaCase
    {
        public string id;
        public string title;
        public string preconditions;
        public string steps;
        public string expected;
        public string disabledReason;
    }

    public enum ReQaVerdict { Passed, Failed, Blocked, Unverified, Pending }

    public sealed class ReQaResult
    {
        public ReQaVerdict Verdict { get; }
        public string Actual { get; }

        public ReQaResult(ReQaVerdict verdict, string actual)
        {
            if (!Enum.IsDefined(typeof(ReQaVerdict), verdict))
                throw new ArgumentOutOfRangeException(nameof(verdict));
            if (string.IsNullOrWhiteSpace(actual))
                throw new ArgumentException("需要记录实际观察或阻塞原因。", nameof(actual));
            Verdict = verdict;
            Actual = actual;
        }
    }

    public abstract class ReQaFeature
    {
        public abstract string Key { get; }
        // Hash of the final CaseBaseline.json bytes reviewed against this implementation.
        public abstract string ReviewedManifestSha256 { get; }
        public abstract bool Supports(string caseId);
        public abstract Task<ReQaResult> RunAsync(
            ReQaCase testCase, Action<string> record, CancellationToken cancellationToken);
    }

    internal sealed class ReQaWindow : EditorWindow
    {
        private const string FeatureRoot = "Assets/Editor/QA/Features";
        private const string ManifestName = "CaseBaseline.json";

        [Serializable]
        private sealed class Manifest
        {
            public string source = "";
            public string version = "";
            public string sheet = "";
            public string sha256 = "";
            public ReQaCase[] cases = Array.Empty<ReQaCase>();
        }

        private string[] paths = Array.Empty<string>();
        private int featureIndex;
        private int caseIndex;
        private string key;
        private string manifestHash;
        private Manifest manifest;
        private ReQaFeature adapter;
        private string loadError;
        private string result = "等待执行。";
        private Vector2 scroll;
        private CancellationTokenSource run;

        [MenuItem("RE QA/功能自动化测试")]
        private static void Open() => GetWindow<ReQaWindow>("功能自动化测试");

        private void OnEnable()
        {
            EditorApplication.playModeStateChanged += OnPlayModeChanged;
            Reload();
        }

        private void OnDisable()
        {
            EditorApplication.playModeStateChanged -= OnPlayModeChanged;
            run?.Cancel();
        }

        private void OnPlayModeChanged(PlayModeStateChange state)
        {
            if (state == PlayModeStateChange.ExitingPlayMode)
                run?.Cancel();
        }

        private void Reload()
        {
            var previous = paths.Length > featureIndex ? paths[featureIndex] : null;
            paths = AssetDatabase.IsValidFolder(FeatureRoot)
                ? AssetDatabase.FindAssets("CaseBaseline t:TextAsset", new[] { FeatureRoot })
                    .Select(AssetDatabase.GUIDToAssetPath)
                    .Where(path => path.EndsWith("/" + ManifestName, StringComparison.Ordinal)
                        && path.Split('/').Length == 6)
                    .OrderBy(path => path, StringComparer.Ordinal)
                    .ToArray()
                : Array.Empty<string>();
            featureIndex = Math.Max(0, Array.IndexOf(paths, previous));
            LoadFeature();
        }

        private void LoadFeature()
        {
            caseIndex = 0;
            manifest = null;
            adapter = null;
            loadError = null;
            if (paths.Length == 0)
                return;

            var path = paths[featureIndex];
            key = Path.GetFileName(Path.GetDirectoryName(path));
            try
            {
                var asset = AssetDatabase.LoadAssetAtPath<TextAsset>(path);
                if (asset == null)
                    throw new InvalidDataException("Unity 尚未导入用例清单。");
                var loaded = JsonUtility.FromJson<Manifest>(asset.text);
                if (loaded?.cases == null || loaded.cases.Length == 0 ||
                    loaded.cases.Any(item => item == null || string.IsNullOrWhiteSpace(item.id)) ||
                    loaded.cases.Select(item => item.id).Distinct(StringComparer.Ordinal).Count()
                        != loaded.cases.Length)
                    throw new InvalidDataException("清单为空或包含重复编号。");
                using (var sha = SHA256.Create())
                    manifestHash = BitConverter.ToString(sha.ComputeHash(asset.bytes)).Replace("-", "");

                var matches = TypeCache.GetTypesDerivedFrom<ReQaFeature>()
                    .Where(type => !type.IsAbstract && !type.ContainsGenericParameters)
                    .Select(type => (ReQaFeature)Activator.CreateInstance(type))
                    .Where(item => item.Key == key)
                    .ToArray();
                if (matches.Length > 1)
                    throw new InvalidDataException("同一功能只允许一个适配器。");
                adapter = matches.SingleOrDefault();
                manifest = loaded;
            }
            catch (Exception exception)
            {
                loadError = exception.GetBaseException().Message;
            }
        }

        private string DisabledReason(ReQaCase item)
        {
            if (!string.IsNullOrWhiteSpace(item.disabledReason))
                return item.disabledReason;
            if (adapter == null)
                return "该功能没有已编译的执行适配器。";
            if (!string.Equals(adapter.ReviewedManifestSha256, manifestHash, StringComparison.OrdinalIgnoreCase))
                return "执行适配器尚未核对当前清单。";
            return adapter.Supports(item.id) ? null : "该用例没有已审核的执行映射。";
        }

        private void OnGUI()
        {
            using (new EditorGUI.DisabledScope(run != null))
            {
                if (GUILayout.Button("重新加载用例")) Reload();
                if (paths.Length == 0)
                {
                    EditorGUILayout.HelpBox("暂无已同步的功能用例。", MessageType.Info);
                    return;
                }

                var feature = EditorGUILayout.Popup("功能", featureIndex,
                    paths.Select(path => Path.GetFileName(Path.GetDirectoryName(path))).ToArray());
                if (feature != featureIndex)
                {
                    featureIndex = feature;
                    LoadFeature();
                }
                if (manifest == null)
                {
                    EditorGUILayout.HelpBox(loadError ?? "用例清单加载失败。", MessageType.Error);
                    return;
                }
                EditorGUILayout.LabelField($"{manifest.source} | {manifest.version} | {manifest.sheet}");
                EditorGUILayout.LabelField($"用例 {manifest.cases.Length} 条");
                caseIndex = EditorGUILayout.Popup("用例", caseIndex, manifest.cases
                    .Select(item => item.id + " " + item.title
                        + (DisabledReason(item) == null ? "" : "（不可执行）")).ToArray());
                var entry = manifest.cases[caseIndex];
                var reason = DisabledReason(entry);
                scroll = EditorGUILayout.BeginScrollView(scroll, GUILayout.MinHeight(120));
                EditorGUILayout.LabelField("前置条件\n" + entry.preconditions, EditorStyles.wordWrappedLabel);
                EditorGUILayout.LabelField("操作步骤\n" + entry.steps, EditorStyles.wordWrappedLabel);
                EditorGUILayout.LabelField("预期结果\n" + entry.expected, EditorStyles.wordWrappedLabel);
                EditorGUILayout.EndScrollView();
                if (reason != null) EditorGUILayout.HelpBox(reason, MessageType.Warning);
                using (new EditorGUI.DisabledScope(!EditorApplication.isPlaying || EditorApplication.isPaused
                    || EditorApplication.isCompiling || reason != null))
                    if (GUILayout.Button("运行所选用例")) Run(entry);
            }

            if (run != null && GUILayout.Button("停止后续操作")) run.Cancel();
            EditorGUILayout.HelpBox(result, MessageType.None);
        }

        // Read-only inspection of the list actually loaded in the window.
        public string GetLoadedCases()
        {
            if (manifest == null)
                return loadError ?? "没有加载用例清单。";
            var entries = manifest.cases.Select(item => $"{item.id}\t{item.title}\t{DisabledReason(item) ?? "可执行"}");
            return $"{key}\t{manifest.source}\t{manifest.version}\t{manifest.sheet}\t{manifest.sha256}\t{manifestHash}\n"
                + string.Join("\n", entries);
        }

        private async void Run(ReQaCase entry)
        {
            if (run != null || !EditorApplication.isPlaying || EditorApplication.isPaused ||
                EditorApplication.isCompiling || DisabledReason(entry) != null)
                return;

            try
            {
                var path = Path.Combine(Path.GetDirectoryName(Application.dataPath), paths[featureIndex]);
                using (var sha = SHA256.Create())
                using (var stream = File.OpenRead(path))
                {
                    var currentHash = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
                    if (currentHash != manifestHash)
                    {
                        result = "磁盘清单与当前加载版本不同，请重新导入并核对。";
                        return;
                    }
                }
            }
            catch (Exception exception) when (exception is IOException || exception is UnauthorizedAccessException)
            {
                result = "无法核对磁盘清单。" + exception.Message;
                return;
            }

            var prefix = $"[RE QA][{key}][{entry.id}][{manifest.sha256}]";
            run = new CancellationTokenSource();
            result = $"{entry.id} 执行中";
            Debug.Log($"{prefix} {result}");
            try
            {
                var outcome = await adapter.RunAsync(entry, note => Debug.Log($"{prefix} {note}"), run.Token);
                run.Token.ThrowIfCancellationRequested();
                result = $"{entry.id} {outcome.Verdict} {outcome.Actual}";
            }
            catch (OperationCanceledException)
            {
                result = $"{entry.id} 未验证。执行已停止，需核对已经提交的操作。";
            }
            catch (Exception exception)
            {
                result = $"{entry.id} 未验证。{exception.GetBaseException().Message}";
                Debug.LogException(exception);
            }
            finally
            {
                run.Dispose();
                run = null;
                Debug.Log($"{prefix} {result}");
                Repaint();
            }
        }
    }
}
