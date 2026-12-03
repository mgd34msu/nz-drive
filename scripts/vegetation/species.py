"""Species and model archetypes for NZ-Drive vegetation.

A crown in data/real/vegetation/trees.csv has a measured type (conifer, columnar, broadleaf, shrub). It is mapped to
a real species by evidence (council species records nearby, land cover, water, altitude, slope, town or rural), and
the species is drawn with a model archetype (the meshes available; see MODELS in nz_vegetation.py).
"""

# archetype id -> (name, shape class for the far proxy, description of the models used)
ARCHETYPES = {
    0: ("DFIR", "cone", "Douglas fir and larch: Megaplants Norway Spruce (static Nanite assembly), Poly Haven fir_tree_01"),
    1: ("WILD_YOUNG", "cone", "young wilding conifers < 8 m: Poly Haven pine_sapling_medium, fir_sapling_medium, fir_sapling"),
    2: ("PINE", "pine", "radiata, Corsican and lodgepole pine: Poly Haven pine_tree_01"),
    3: ("MACRO", "pine", "macrocarpa, Leyland and other cypress: Megaplants Himalayan Cedar"),
    4: ("LOMBARDY", "column", "Lombardy poplar: Megaplants Black Poplar scaled to the measured narrow crown"),
    5: ("POPLAR", "round", "black and other poplars: Megaplants Black Poplar"),
    6: ("BIG_DECID", "round", "oak, sycamore, ash, elm, lime, chestnut, eucalyptus: Black Poplar, Poly Haven jacaranda_tree / island_tree_01"),
    7: ("WILLOW", "round", "crack willow: Poly Haven island_tree_03 / island_tree_02 (multi-stem), Black Poplar"),
    8: ("BIRCH", "oval", "silver birch: Megaplants Silver Birch"),
    9: ("SMALL_DECID", "round", "rowan, cherry, maple, fruit and other garden trees: Megaplants Rowan, Poly Haven tree_small_02"),
    10: ("BEECH", "round", "mountain beech: Megaplants Rowan (substitute)"),
    11: ("CABBAGE", "palm", "cabbage tree (Cordyline australis): procedural"),
    12: ("FLAX", "tuft", "harakeke / NZ flax: procedural"),
    13: ("SHRUB_GREEN", "blob", "broom, kanuka, manuka, garden shrubs: Poly Haven searsia_lucida, Megaplants Heather"),
    14: ("SHRUB_GREY", "blob", "matagouri, sweet briar, hawthorn scrub: Poly Haven searsia_burchellii, wild_rooibos_bush"),
    15: ("FERN", "tuft", "bracken: Megaplants Bracken Fern"),
    16: ("HEDGE_CLIPPED", "box", "clipped hedge module (procedural)"),
    17: ("HEDGE_NATURAL", "box", "untrimmed hedge / scrub-hedge module (procedural)"),
}
ARCH = {v[0]: k for k, v in ARCHETYPES.items()}

# species -> (archetype name, typical max height m, broad type)
SPECIES = {
    "douglas_fir": ("DFIR", 55, "conifer"),
    "european_larch": ("DFIR", 35, "conifer"),
    "wilding_conifer_young": ("WILD_YOUNG", 9, "conifer"),
    "radiata_pine": ("PINE", 45, "conifer"),
    "corsican_pine": ("PINE", 35, "conifer"),
    "lodgepole_pine": ("PINE", 25, "conifer"),
    "macrocarpa": ("MACRO", 30, "conifer"),
    "leyland_cypress": ("MACRO", 25, "conifer"),
    "garden_conifer": ("MACRO", 20, "conifer"),
    "lombardy_poplar": ("LOMBARDY", 32, "columnar"),
    "fastigiate_oak": ("LOMBARDY", 20, "columnar"),
    "black_poplar": ("POPLAR", 32, "broadleaf"),
    "crack_willow": ("WILLOW", 22, "broadleaf"),
    "english_oak": ("BIG_DECID", 28, "broadleaf"),
    "sycamore": ("BIG_DECID", 28, "broadleaf"),
    "ash": ("BIG_DECID", 28, "broadleaf"),
    "elm": ("BIG_DECID", 28, "broadleaf"),
    "lime": ("BIG_DECID", 25, "broadleaf"),
    "sweet_chestnut": ("BIG_DECID", 25, "broadleaf"),
    "horse_chestnut": ("BIG_DECID", 25, "broadleaf"),
    "plane": ("BIG_DECID", 30, "broadleaf"),
    "liquidambar": ("BIG_DECID", 22, "broadleaf"),
    "eucalyptus": ("BIG_DECID", 40, "broadleaf"),
    "walnut": ("BIG_DECID", 20, "broadleaf"),
    "european_beech": ("BIG_DECID", 28, "broadleaf"),
    "silver_birch": ("BIRCH", 22, "broadleaf"),
    "rowan": ("SMALL_DECID", 12, "broadleaf"),
    "cherry": ("SMALL_DECID", 10, "broadleaf"),
    "maple": ("SMALL_DECID", 16, "broadleaf"),
    "fruit_tree": ("SMALL_DECID", 9, "broadleaf"),
    "whitebeam": ("SMALL_DECID", 14, "broadleaf"),
    "hawthorn": ("SMALL_DECID", 9, "broadleaf"),
    "native_small_tree": ("SMALL_DECID", 10, "broadleaf"),   # kowhai, ribbonwood, lancewood, pittosporum
    "garden_tree": ("SMALL_DECID", 14, "broadleaf"),
    "mountain_beech": ("BEECH", 20, "broadleaf"),
    "kanuka": ("SHRUB_GREEN", 8, "broadleaf"),
    "cabbage_tree": ("CABBAGE", 12, "broadleaf"),
    "flax": ("FLAX", 3, "shrub"),
    "broom": ("SHRUB_GREEN", 3, "shrub"),
    "manuka": ("SHRUB_GREEN", 4, "shrub"),
    "garden_shrub": ("SHRUB_GREEN", 4, "shrub"),
    "matagouri": ("SHRUB_GREY", 4, "shrub"),
    "sweet_briar": ("SHRUB_GREY", 3, "shrub"),
    "bracken": ("FERN", 1.5, "shrub"),
}
SPECIES_LIST = list(SPECIES.keys())
SP = {n: i for i, n in enumerate(SPECIES_LIST)}


def council_species(name: str):
    """Map a QLDC park-trees species label ('Quercus robur - English Oak') to a SPECIES key, or None."""
    n = (name or "").lower()
    rules = [
        ("pseudotsuga", "douglas_fir"), ("larix", "european_larch"), ("radiata", "radiata_pine"),
        ("pinus nigra", "corsican_pine"), ("contorta", "lodgepole_pine"), ("pinus", "radiata_pine"),
        ("macrocarpa", "macrocarpa"), ("leylandii", "leyland_cypress"), ("cupress", "leyland_cypress"),
        ("chamaecyparis", "garden_conifer"), ("thuja", "garden_conifer"), ("abies", "douglas_fir"),
        ("picea", "douglas_fir"), ("sequoia", "garden_conifer"), ("cedrus", "garden_conifer"),
        ("taxus", "garden_conifer"), ("podocarpus", "garden_conifer"), ("prumnopitys", "garden_conifer"),
        ("dacrydium", "garden_conifer"), ("juniper", "garden_conifer"),
        ("italica", "lombardy_poplar"), ("fastigiata", "fastigiate_oak"), ("populus", "black_poplar"),
        ("salix", "crack_willow"), ("quercus", "english_oak"), ("pseudoplatanus", "sycamore"),
        ("fraxinus", "ash"), ("ulmus", "elm"), ("tilia", "lime"), ("castanea", "sweet_chestnut"),
        ("aesculus", "horse_chestnut"), ("platanus", "plane"), ("liquidambar", "liquidambar"),
        ("eucalyptus", "eucalyptus"), ("juglans", "walnut"), ("fagus", "european_beech"),
        ("betula", "silver_birch"), ("sorbus aucuparia", "rowan"), ("sorbus", "whitebeam"),
        ("prunus", "cherry"), ("malus", "fruit_tree"), ("pyrus", "fruit_tree"), ("acer", "maple"),
        ("crataegus", "hawthorn"), ("nothofagus", "mountain_beech"), ("kunzea", "kanuka"),
        ("leptospermum", "manuka"), ("cordyline", "cabbage_tree"), ("phormium", "flax"),
        ("sophora", "native_small_tree"), ("plagianthus", "native_small_tree"), ("pseudopanax", "native_small_tree"),
        ("pittosporum", "native_small_tree"), ("hoheria", "native_small_tree"), ("griselinia", "garden_shrub"),
        ("coprosma", "garden_shrub"), ("hebe", "garden_shrub"), ("olearia", "garden_shrub"),
        ("alnus", "garden_tree"), ("gleditsia", "garden_tree"), ("carpinus", "garden_tree"),
        ("robinia", "garden_tree"), ("liriodendron", "garden_tree"), ("cercidiphyllum", "garden_tree"),
        ("magnolia", "garden_tree"), ("catalpa", "garden_tree"), ("ginkgo", "garden_tree"),
        ("metasequoia", "garden_conifer"), ("cornus", "garden_tree"), ("nyssa", "garden_tree"),
        ("ilex", "garden_tree"), ("laburnum", "garden_tree"), ("arbutus", "garden_tree"),
    ]
    for key, sp in rules:
        if key in n:
            return sp
    return None
