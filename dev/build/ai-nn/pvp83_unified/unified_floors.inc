// Cross-floor movement (research build only). Included inside namespace pvz::typed72app::unified,
// after danger.inc and before unified_mover.inc.
//
// The map is a grid of cells; a hero "node" is (col,row) with the hero's feet on the top edge of
// cell `row` (y ~= row*tile-2). Nodes are standing places (solid or water cell under the feet,
// open cell above) and ladder places (a ladder cell at the body or under the feet). Edges:
//   walk     (c,r)->(c+-1,r)                 both nodes
//   step up  (c,r)->(c+-1,r-1)               standing target, jump
//   drop     (c,r)->(c+-1,r+d), d=1..4       standing target, open cells on the way down
//   climb    (c,r)->(c,r+-1)                 both ladder places
// Paths are planned by Dijkstra over a window around the hero, and executed one edge at a
// time, re-planned every control tick, so drift, knock-back and failed jumps just re-plan.
namespace floors {
struct Node {int c=0,r=0;};
struct Plan {
    int cols=0,rows=0,c0=0,span=0;                 // window: columns c0..c0+span-1 (wrapped)
    std::vector<double> cost;std::vector<int> prev;std::vector<uint8_t> kind;   // kind: 0 walk/step/drop, 1 climb
    int index(int c,int r)const{int k=((c-c0)%cols+cols)%cols;return k<span&&r>=0&&r<rows?r*span+k:-1;}
};
inline bool solid(const ai::View& v,int c,int r){
    if(r<0)return false;if(r>=int(v.tiles.size()))return true;
    const int cols=int(v.tiles[0].size());c=((c%cols)+cols)%cols;return v.tiles[size_t(r)][size_t(c)].solid;
}
inline bool ladder(const ai::View& v,int c,int r){
    if(r<0||r>=int(v.tiles.size()))return false;
    const int cols=int(v.tiles[0].size());c=((c%cols)+cols)%cols;
    const auto& cell=v.tiles[size_t(r)][size_t(c)];
    return !cell.solid&&(cell.ladder||cell.kind=="梯子块"||cell.kind=="梯子"||cell.kind=="扶梯"||cell.kind=="上端梯子块"||cell.kind=="下端梯子块"||cell.kind=="孤独梯子块");
}
inline bool standing(const ai::View& v,int c,int r){
    if(r<=0||r>=int(v.tiles.size()))return false;
    const int cols=int(v.tiles[0].size());c=((c%cols)+cols)%cols;
    const auto& cell=v.tiles[size_t(r)][size_t(c)];
    if(solid(v,c,r-1))return false;
    // water: only the surface row counts as a place (the hero floats); no standing on a pool floor
    const auto& above=v.tiles[size_t(r-1)][size_t(c)];
    if(above.water)return false;
    return cell.solid||cell.water;
}
inline bool on_ladder(const ai::View& v,int c,int r){return ladder(v,c,r-1)||(ladder(v,c,r)&&!solid(v,c,r-1));}
inline bool node(const ai::View& v,int c,int r){return standing(v,c,r)||on_ladder(v,c,r);}
inline int row_of(double y,double tile){return int(std::lround((y+2.)/tile));}
inline double y_of(int r,double tile){return double(r)*tile+8.;}   // observed standing y ~ row*tile+10

// The hero's node: its column and the nearest node row within one row of its feet.
inline std::optional<Node> locate(const ai::View& v,double x,double y){
    const double tile=v.tile;const int c=int(std::floor(x/tile)),r=row_of(y,tile);
    for(int d:{0,1,-1})if(node(v,c,r+d))return Node{c,r+d};
    return std::nullopt;
}

inline Plan plan(const ai::View& v,Node from,int radius){
    Plan p;p.rows=int(v.tiles.size());p.cols=v.tiles.empty()?0:int(v.tiles[0].size());
    p.span=std::min(p.cols,2*radius+1);p.c0=from.c-p.span/2;
    p.cost.assign(size_t(p.rows*p.span),1e18);p.prev.assign(p.cost.size(),-1);p.kind.assign(p.cost.size(),0);
    using Q=std::pair<double,int>;std::priority_queue<Q,std::vector<Q>,std::greater<Q>> q;
    const int s=p.index(from.c,from.r);if(s<0)return p;
    p.cost[size_t(s)]=0;q.push({0.,s});
    auto relax=[&](int at,int c,int r,double w,uint8_t k){
        const int j=p.index(c,r);if(j<0)return;
        const double nc=p.cost[size_t(at)]+w;
        if(nc<p.cost[size_t(j)]){p.cost[size_t(j)]=nc;p.prev[size_t(j)]=at;p.kind[size_t(j)]=k;q.push({nc,j});}
    };
    while(!q.empty()){
        const auto [d,at]=q.top();q.pop();
        if(d>p.cost[size_t(at)])continue;
        const int r=at/p.span,c=p.c0+at%p.span;
        const bool st=standing(v,c,r),ld=on_ladder(v,c,r);
        for(int dc:{-1,1}){
            const int nc=c+dc;
            if(node(v,nc,r)&&!solid(v,nc,r-1))relax(at,nc,r,1.,0);
            if(st&&standing(v,nc,r-1)&&!solid(v,c,r-2)&&!solid(v,nc,r-2))relax(at,nc,r-1,1.6,0);
            if((st||ld)&&!solid(v,nc,r)&&!solid(v,nc,r-1)){
                for(int k=1;k<=4;++k){
                    if(solid(v,nc,r+k-1))break;
                    if(standing(v,nc,r+k)){relax(at,nc,r+k,1.+.25*k,0);break;}
                    if(on_ladder(v,nc,r+k)&&ladder(v,nc,r+k-1)){relax(at,nc,r+k,1.+.25*k,0);break;}
                }
            }
        }
        if(ld||ladder(v,c,r)||ladder(v,c,r-1)){
            if(on_ladder(v,c,r-1)&&ladder(v,c,r-1))relax(at,c,r-1,1.,1);
            if(on_ladder(v,c,r+1)&&(ladder(v,c,r)||ladder(v,c,r+1)))relax(at,c,r+1,1.,1);
        }
    }
    return p;
}

// First edge of the path to `goal`: the next node and whether it is a climb.
inline std::optional<std::pair<Node,bool>> first_step(const Plan& p,Node from,Node goal){
    int j=p.index(goal.c,goal.r);const int s=p.index(from.c,from.r);
    if(j<0||s<0||p.cost[size_t(j)]>=1e17)return std::nullopt;
    if(j==s)return std::make_pair(goal,false);
    while(p.prev[size_t(j)]!=s){j=p.prev[size_t(j)];if(j<0)return std::nullopt;}
    return std::make_pair(Node{p.c0+j%p.span,j/p.span},bool(p.kind[size_t(j)]));
}
}  // namespace floors
