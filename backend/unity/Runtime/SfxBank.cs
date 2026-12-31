using System;
using UnityEngine;

namespace AudioMaster
{
    /// <summary>All takes of one sound. Plays a random take, never the same one twice in a row.</summary>
    [CreateAssetMenu(menuName = "AudioMaster/SFX Bank", fileName = "NewSfxBank")]
    public class SfxBank : ScriptableObject
    {
        public AudioClip[] clips = new AudioClip[0];
        [Range(0f, 1f)] public float volume = 1f;
        [Range(0f, 6f), Tooltip("Random volume drop per play, in dB")] public float volumeJitterDb = 1f;
        [Range(0f, 3f), Tooltip("Random pitch change per play, in semitones")] public float pitchJitter = 0.3f;
        [Range(0f, 1f), Tooltip("0 = 2D (UI, music), 1 = 3D (in the world)")] public float spatialBlend = 1f;
        public bool loop;

        [NonSerialized] private int lastIndex = -1;

        public AudioClip NextClip()
        {
            if (clips == null || clips.Length == 0) return null;
            int index = UnityEngine.Random.Range(0, clips.Length);
            if (clips.Length > 1 && index == lastIndex)
                index = (index + UnityEngine.Random.Range(1, clips.Length)) % clips.Length;
            lastIndex = index;
            return clips[index];
        }

        public void Play(AudioSource source)
        {
            AudioClip clip = NextClip();
            if (clip == null || source == null) return;
            source.spatialBlend = spatialBlend;
            if (loop)
            {
                source.pitch = 1f;
                source.volume = volume;
                source.loop = true;
                source.clip = clip;
                source.Play();
                return;
            }
            source.pitch = Mathf.Pow(2f, UnityEngine.Random.Range(-pitchJitter, pitchJitter) / 12f);
            source.PlayOneShot(clip, volume * Mathf.Pow(10f, -UnityEngine.Random.Range(0f, volumeJitterDb) / 20f));
        }
    }
}
