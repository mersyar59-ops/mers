# FILE: shared/translator.py (COMBINED VERSION)

import json
import os
import logging

LOGGER = logging.getLogger(__name__)


class Translator:
    def __init__(self):
        self._translations_cache = {}
        self._is_reloading = False

    def load_language(self, lang_code="fa"):
        """
        Loads all .json language files from disk into the cache.
        """
        LOGGER.info(f"--- [Translator] Loading language '{lang_code}' ---")
        
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        lang_dir = os.path.join(project_root, 'strings', lang_code)
        
        if not os.path.isdir(lang_dir):
            LOGGER.error(f"[Translator] Language directory not found: {lang_dir}")
            return

        new_translations = {}
        json_files = [f for f in os.listdir(lang_dir) if f.endswith('.json')]

        for file_name in json_files:
            file_path = os.path.join(lang_dir, file_name)
            namespace = os.path.splitext(file_name)[0]
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    new_translations[namespace] = data
            except Exception as e:
                LOGGER.error(f"[Translator] Failed to load '{file_name}': {e}")
        
        self._translations_cache = new_translations
        total_keys = sum(len(v) for v in self._translations_cache.values() if isinstance(v, dict))
        LOGGER.info(f"--- [Translator] Loaded {len(self._translations_cache)} namespaces, {total_keys} keys ---")

    def get(self, key, **kwargs):
        """
        Retrieves a translation string with backward compatibility.
        
        Supports:
        1. Modern: 'namespace.key.subkey' (e.g., 'marzban.marzban_display.title')
        2. Legacy: 'key.subkey' (e.g., 'marzban_display.title') - searches all namespaces
        """
        if not self._translations_cache:
            self.load_language("fa")

        if '.' not in key:
            LOGGER.warning(f"[Translator] Invalid key format: '{key}'")
            return key

        # --- Method 1: Try as namespace.path (modern format) ---
        result = self._try_namespaced_key(key, **kwargs)
        if result is not None:
            return result

        # --- Method 2: Try legacy format (search all namespaces) ---
        result = self._try_legacy_key(key, **kwargs)
        if result is not None:
            return result

        # --- Method 3: Reload and retry ---
        if not self._is_reloading:
            LOGGER.debug(f"[Translator] Key '{key}' not found, reloading...")
            self._is_reloading = True
            self.load_language("fa")
            self._is_reloading = False
            
            # Retry modern
            result = self._try_namespaced_key(key, **kwargs)
            if result is not None:
                return result
            
            # Retry legacy
            result = self._try_legacy_key(key, **kwargs)
            if result is not None:
                return result

        LOGGER.warning(f"[Translator] Key '{key}' not found")
        return key

    def _try_namespaced_key(self, key, **kwargs):
        """Try to get value using namespace.path format."""
        parts = key.split('.')
        if len(parts) < 2:
            return None
        
        namespace = parts[0]
        if namespace not in self._translations_cache:
            return None
        
        return self._navigate_and_format(
            self._translations_cache[namespace], 
            parts[1:], 
            **kwargs
        )

    def _try_legacy_key(self, key, **kwargs):
        """Try to find key in all namespaces (legacy support)."""
        parts = key.split('.')
        
        for namespace_data in self._translations_cache.values():
            if isinstance(namespace_data, dict):
                result = self._navigate_and_format(namespace_data, parts, **kwargs)
                if result is not None:
                    return result
        
        return None

    def _navigate_and_format(self, data, keys, **kwargs):
        """Navigate through nested dict and format the result."""
        try:
            value = data
            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return None
            
            if not isinstance(value, str):
                return None
            
            if kwargs:
                try:
                    return value.format(**kwargs)
                except KeyError as e:
                    LOGGER.warning(f"[Translator] Missing format key {e}")
                    return value
            
            return value
            
        except (KeyError, TypeError):
            return None

    def _get_from_dict(self, dictionary, key, **kwargs):
        """Helper function for backward compatibility."""
        keys = key.split('.')
        value = dictionary
        for k in keys:
            value = value[k]
        
        if kwargs:
            return value.format(**kwargs)
        return value


# --- SINGLETON INSTANCE AND ALIASES ---

translator = Translator()
get = translator.get
_ = translator.get


def init_translator():
    """Initializes the translator at startup."""
    translator.load_language("fa")