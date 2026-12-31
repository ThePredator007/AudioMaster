using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

namespace AudioMaster.EditorTools
{
    /// <summary>
    /// Gives clips exported by AudioMaster their import settings, and keeps one SfxBank per exported sound.
    /// Settings apply on first import only, and an existing bank only gets its clips updated, so manual changes stay.
    /// </summary>
    public class AudioMasterImporter : AssetPostprocessor
    {
        private const string ManifestSuffix = "_manifest.json";

        [Serializable] private class Manifest { public string generator; public Hints unity_import_hints; public Entry[] files; }
        [Serializable] private class Hints { public string load_type; public float spatial_blend; public bool loop; }
        [Serializable] private class Entry { public string filename; }

        private static Manifest Read(string path)
        {
            try
            {
                var manifest = JsonUtility.FromJson<Manifest>(File.ReadAllText(path));
                bool ours = manifest != null && manifest.generator == "AudioMaster" && manifest.files != null;
                return ours && manifest.unity_import_hints != null ? manifest : null;
            }
            catch (Exception e) when (e is ArgumentException || e is IOException)
            {
                return null;
            }
        }

        private void OnPreprocessAudio()
        {
            if (!assetImporter.importSettingsMissing) return;
            string clipName = Path.GetFileName(assetPath);
            Manifest manifest = Directory.GetFiles(Path.GetDirectoryName(assetPath), "*" + ManifestSuffix)
                .Select(Read)
                .FirstOrDefault(m => m != null && m.files.Any(f => f.filename == clipName));
            if (manifest == null) return;

            var importer = (AudioImporter)assetImporter;
            // Files already have the right channel count; Force To Mono would also normalize away their levels
            importer.forceToMono = false;
            AudioImporterSampleSettings settings = importer.defaultSampleSettings;
            if (Enum.TryParse(manifest.unity_import_hints.load_type, out AudioClipLoadType loadType))
                settings.loadType = loadType;
            settings.compressionFormat = AudioCompressionFormat.Vorbis;
            settings.quality = 0.85f;
            settings.sampleRateSetting = AudioSampleRateSetting.PreserveSampleRate;
            importer.defaultSampleSettings = settings;
        }

        private static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            foreach (string path in imported.Where(p => p.EndsWith(ManifestSuffix, StringComparison.Ordinal)))
            {
                Manifest manifest = Read(path);
                if (manifest == null) continue;
                string folder = Path.GetDirectoryName(path).Replace('\\', '/');
                AudioClip[] clips = manifest.files
                    .Select(f => AssetDatabase.LoadAssetAtPath<AudioClip>(folder + "/" + f.filename))
                    .Where(c => c != null)
                    .ToArray();
                if (clips.Length == 0) continue;

                string bankPath = path.Substring(0, path.Length - ManifestSuffix.Length) + "_bank.asset";
                var bank = AssetDatabase.LoadAssetAtPath<SfxBank>(bankPath);
                if (bank == null)
                {
                    bank = ScriptableObject.CreateInstance<SfxBank>();
                    bank.spatialBlend = manifest.unity_import_hints.spatial_blend;
                    bank.loop = manifest.unity_import_hints.loop;
                    bank.clips = clips;
                    AssetDatabase.CreateAsset(bank, bankPath);
                }
                else
                {
                    bank.clips = clips;
                    EditorUtility.SetDirty(bank);
                    AssetDatabase.SaveAssetIfDirty(bank);
                }
            }
        }
    }
}
