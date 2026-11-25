from .DBHTMLBase import DBHTMLBase
from .gen_level0 import GenLevel0Mixin
from .gen_level1 import GenLevel1Mixin
from .gen_drv_level1 import GenDRVLevel1Mixin
from .gen_level2_3_4 import GenLevel234Mixin

class DBHTMLGenerator(GenLevel0Mixin, GenLevel1Mixin, GenDRVLevel1Mixin, GenLevel234Mixin, DBHTMLBase):
    """Generates the Level 0-4 STA HTML reports directly from the SQLite Database."""
    
    def generate_all(self):
        print("[DBHTMLGenerator] Generating Level 0 (index.html)...")
        self.gen_level0_html()
        
        print("[DBHTMLGenerator] Generating Level 1 (Version Summary)...")
        self.gen_level1_html()
        
        print("[DBHTMLGenerator] Generating DRV Level 1 (DRV Version Summary)...")
        self.gen_drv_level1_html()
        
        print("[DBHTMLGenerator] Generating Levels 2, 3, and 4 (Details)...")
        self.generate_levels_2_3_4()
        
        print("[DBHTMLGenerator] HTML generation completed successfully.")
