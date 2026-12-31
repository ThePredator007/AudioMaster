using UnityEngine;

namespace AudioMaster
{
    /// <summary>
    /// Plays an SfxBank. Call Play() from code, a UI Button, or an Animation Event.
    /// For several sounds on one object (a reload), use the Animation Event PlayBank and drop the bank in its Object field.
    /// </summary>
    [RequireComponent(typeof(AudioSource))]
    public class SfxPlayer : MonoBehaviour
    {
        public SfxBank bank;
        public bool playOnEnable;

        private AudioSource source;

        private AudioSource Source => source != null ? source : source = GetComponent<AudioSource>();

        private void Reset() => GetComponent<AudioSource>().playOnAwake = false;

        private void OnEnable()
        {
            if (playOnEnable) Play();
        }

        public void Play()
        {
            if (bank != null) bank.Play(Source);
        }

        public void PlayBank(Object other)
        {
            if (other is SfxBank otherBank) otherBank.Play(Source);
        }

        public void Stop() => Source.Stop();
    }
}
