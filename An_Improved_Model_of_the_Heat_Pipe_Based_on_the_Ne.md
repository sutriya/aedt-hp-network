## An Improved Model of the Heat Pipe Based on the Network Method Applied on a Heat Pipe Cooled Reactor

Yuchuan Guo1 , Zilin Su1 , Zeguang Li 1 \*, Kan Wang1 and Xuanyi Liu2

1 Department of Engineering Physics, Tsinghua University, Beijing, China, 2 Department of Physics, Beijing Normal University,

Beijing, China

## OPEN ACCESS

Edited by:

ENEA Bologna Research Centre, Italy

Fulvio Mascari,

Reviewed by:

Fulong Zhao,

Harbin Engineering University, China Juan Manuel Belman-Flores, University of Guanajuato, Mexico Andrea Bersano, Italian National Agency for New

Technologies, Energy and Sustainable

Economic Development (ENEA), Italy

\*Correspondence:

As the unique piece of heat transport equipment in a heat pipe cooled reactor, an accurate simulation of the heat pipe is helpful for understanding the real behavior of the reactor core and the reactor system. Based on the network method, an improved model for the heat pipe which considers the heat conductance in the wall, the vapor flow in the vapor space, and the liquid flow in the wick is proposed. Meanwhile, the gravity term is also added to the flow equation. Compared with the experimental results of a copper-water heat pipe, the validity of this model is verified. Then, a high-temperature sodium heat pipe of 1.0 m length is selected as the study object. Based on the analysis, it can be found that the total temperature difference of the heat pipe is 31.7 K, and the temperature drop caused by the vapor flow is only 2.6 K. As for the flow pressure drop in the heat pipe, the pressure drop is mainly concentrated in the wick region, which is 8,422.47 Pa, and the pressure drop in the vapor space is only 896.68 Pa. In cases of non-uniform heating and cooling, high heat leakage, and inclined operation, results indicate that the greater the non-uniformity of heating or cooling, the greater will be the temperature drop of the heat pipe. With the increase of heat leakage, the operating temperature of the heat pipe decreases significantly, and the total temperature drop increases. The heat pipe can operate at all positive inclination angles, but when the inclination angle exceeds−30°, the heat pipe will reach the capillary limit, and it may be damaged. All of these results can provide support for the design and simulation of a heat pipe cooled reactor.

lizeguang@tsinghua.edu.cn

Zeguang Li

Specialty section:

This article was submitted to

a section of the journal

Nuclear Energy,

Keywords: heat pipe, network method, heat leakage, gravity, inclined operation

## 1 INTRODUCTION

Frontiers in Energy Research Received: 05 January 2022 Accepted: 29 March 2022 Published: 05 May 2022

Benefiting from the compact structure, low weight, and high reliability, a heat pipe cooled reactor can be widely used in aerospace, mobile power stations, deep-water exploration, and other fields. Many preliminary designs of heat pipe cooled reactor systems have been proposed, such as the Kilopower system (Poston et al., 2019), the Heatpipe-Operated Mars Exploration Reactor (HOMER) system (Poston, 2001), the (Heat Pipe-Segmented Thermoelectric Module Converter (HP-STMC) system (El-Genk and Tournier, 2004), the MegaPower reactor system (McClure et al., 2015), the eVinci reactor system (Swartz et al., 2021), and the Aurora reactor (Kadak, 2017). As the unique piece of equipment of fission heat absorption, the stable operation of the heat pipe is critical for the safety of the reactor system. Operating characteristics of the heat pipe can directly affect the power variation and temperature distribution of the reactor core. The accurate simulation of the heat pipe is important for reactor simulation and reactor design.

Citation:

Guo Y, Su Z, Li Z, Wang K and Liu X

(2022) An Improved Model of the Heat

Pipe Based on the Network Method

Applied on a Heat Pipe Cooled Reactor. Front. Energy Res. 10:848799. doi: 10.3389/fenrg.2022.848799

|                                                         |                   | Heat Leakage |                 |
|---------------------------------------------------------|-------------------|--------------|-----------------|
| Vapor Space Wick Wall                                   | Heat Absorption 1 |              | Heat Release    |
| Insulating Layer Vapor Flow Liquid Backflow             |                   |              |                 |
| Evaporation Cor ndensation Heat Leakage Heat Conduction | Heat Absorption   | Heat Leakage | le at R Release |
|                                                         | Evaporator        | Adiabatic    | Condenser       |

<span id="page-1-0"></span>

FIGURE 1 | Basic diagram of the heat pipe structure and main heat transfer process.

During the operation, the phenomena of heat conductance, heat convection, evaporation, and condensation exist in the heat pipe. Figure 1 shows the basic composition and the heat transport of the heat pipe. It is composed of a wall, wick, vapor space, and insulating layer. The wick consists of a porous structure and liquefied working medium. As for the porous structure, it can be wrapped screen, sintered metal, groove, open artery, or other types. Along the axial direction, it is divided into an evaporator, adiabatic section, and condenser. When it is heated, the working medium evaporates and generates vapor flows to the condenser with the effective pressure head. Then, the latent heat released by condensation transfers to the secondary by axial heat conduction and heat convection. With the pumping head of capillarity, the liquefied working medium flows back to the evaporator, thus completing the heat transfer circulation. Because of the temperature difference between the heat pipe and the environment, there will be a certain amount of heat lost to the environment through the insulating layer. Moreover, the heat transfer capacity of the heat pipe is always limited by heat transfer limitations such as the capillary limit, sonic limit, boiling limit, and entrainment limit (Busse, 1973), (Faghri, 1995), (Levy and Chou, 1973).

So far, many theoretical analyses (Tournier and El-Genk, 1994; Tournier and El-Genk, 1996; Rice and Faghri, 2007) and experimental studies (El-Genk and Lianmin, 1993; Kim and Peterson, 1995; Xu and Zhang, 2005) have been carried out. In 1965, Cotter (1965) proposed the theory of the heat pipe for the first time, which laid the foundation for theoretical analyses of heat pipes. Cao and Faghri (1991) and (Cao and Faghri, 1993a) described vapor flow using two-dimensional Navier–Stokes (N–S) equations of compressible vapor and derived mass and energy transfer equations at the vapor–liquid interface. In the early startup period of hightemperature heat pipe operations, Cao and Faghri (1993b) adopted the self-diffusion model of rarefied vapor to describe vapor flow. The Knudsen number was chosen to judge the flow type of the vapor. However, this model still assumed that there was only heat conduction in the wick region. Heat transport caused by the backflow was also ignored. Faghri and Harley

(1994) presented a transient lumped formulation for heat pipes. Because of the “isothermal” characteristics of the heat pipe, Faghri et al. treated the heat pipe as a control volume with uniform temperature distribution. Although this method greatly simplified modeling, only the lumped temperature was calculated which was insufficient to understand the operation characteristics of a heat pipe. Zuo and Faghri (1998) simplified the heat transportation of a heat pipe as heat conduction, ignoring the backflow in the wick and the temperature drop in the vapor space. The network model was established. Compared with the lumped model, it took the actual process of heat transportation into consideration and could obtain more information about the operation of the heat pipe. Therefore, it was widely used for the fast calculation of heat pipe performance. However, this model could not calculate the fluid flow and pressure drop during the operation. Ferrandi et al. (2013), inheriting the basic idea of the network model, regarded vapor flow as an adiabatic flow of compressible fluid to preliminarily analyze the vapor flow. However, in this model, the heat transfer between the vapor space and the wick in the adiabatic region and fluid backflow were both ignored, leading to the incapability of calculating the real temperature distribution of the heat pipe.

In recent years, many researchers have used the computational fluid dynamics (CFD) method to simulate the heat transport characteristics of heat pipes. Alizadehdakhel et al. (2010) had investigated the effect of input heat flow and fill ratio on the performance of the thermosiphon. They showed that the CFD method was useful for calculating the complex flow and heat transfer in the thermosiphon. Annamalai and Ramalingam (2011) had analyzed the characteristics of heat pipes using ANSYS CFX. They concluded that for efficient operation of the heat pipe; the condenser surface should be exposed to circulating water with a high convective coefficient, or a higher heat transfer area is required with the addition of fins in the condenser section. Lin et al. (2013) had studied the heat transfer mechanism of a miniature oscillating heat pipe (MOHP) using ANSYS FLUENT. The volume of the fluid (VOF) model and a mixture model were used for comparison. Results showed

| A             | thickness Ti |  |
|---------------|--------------|--|
| Q             |              |  |
| Node division |              |  |

<span id="page-2-2"></span>FIGURE 2 | Traditional network model for a heat pipe.

that the mixture model was more suitable for the two-phase flow simulation in an MOHP. Boothaisong et al. (2015) had established a three-dimensional model to simulate the heat transfer on heat pipes. The governing equation based on the shape of the pipe was numerically simulated using the finite element method. Yue et al. (2018) had executed the CFD simulation on the heat transfer and flow characteristics of micro-channel separate heat pipes under different filling ratios. The CFD method can realize the three-dimensional modeling of heat pipes. Important phenomena of the two-phase flow, evaporation, condensation, and entrainment can also be simulated. However, it consumes a lot of computing resources and calculates slowly. Moreover, for different sizes and types of heat pipes, geometry establishment and mesh generation have to be carried out which means that the flexibility of the model is poor.

|             | 2 Component |   | Description                                            |
|-------------|-------------|---|--------------------------------------------------------|
|             | Qe          |   | Evaporator heat input                                  |
|             |             | 1 | Evaporator wall (radial direction)                     |
|             | 2           |   | Evaporator wick (radial direction)                     |
|             |             | 3 | Condenser wick (radial direction)                      |
|             |             | 4 | Condenser wall (radial direction)                      |
|             |             | 5 | Adiabatic wick (axial direction)                       |
| th c        |             | 6 | Adiabatic wall (axial direction)                       |
|             | 7           |   | Convective cooling condition (condenser outer surface) |
| Description |             |   |                                                        |

For heat pipe cooled reactor systems, situations of nonuniform heating and cooling, heat leakage, and inclined operation may occur. The existing models either cannot consider these factors comprehensively or have shortcomings of a low calculation efficiency. In this study, an improved model based on the network method is proposed. It realizes the fast and flexible calculation of the heat pipe performance, and it can obtain the variation of temperature, flow rate, pressure drop, and other parameters. After verifying the validity of the model by comparing with the experimental results of the copper-water heat pipe, the operating characteristics of high-temperature sodium heat pipes are analyzed in different cases. The effects of a non-uniform heat transfer, heat leakage, and gravity on heat pipe operations are discussed in detail.

## 2 DESCRIPTION OF THE IMPROVED NETWORK MODEL

First, both the method and main limitations of a network model are described in Section 2.1. In Section 2.2, the improved model is demonstrated, and the conservation equations of each region are established. According to the modification of this model, it can calculate the temperature distribution of the heat pipe and can obtain the flow characteristics and pressure distribution.

<span id="page-2-0"></span>

## 2.1 Network Model for Heat Pipes

Zuo and Faghri (1998) had proposed the classical network model for heat pipes in 1996 (Figure 2), which had been widely used in heat pipe cooled reactor simulation (Yuan et al., 2016). For this model, it was considered that the heat absorbed in the evaporator was transported to the condenser through heat conductance, and the temperature drop caused by the vapor flow was ignored. Meanwhile, it ignored the highspeed vapor flow in the vapor space, the fluid backflow in the wick, and the evaporation/condensation at the vapor–liquid interface. Since only six temperature variables need to be calculated, it can obtain the fast calculation of heat pipe performance. But the information on fluid flow and pressure distribution is lost.

<span id="page-2-1"></span>2.2 Improved Network Model for Heat Pipe Figure 3 shows the node division for this improved model. To account for the non-uniform heat transfer and heat leakage, several temperature nodes are set in each region. The actual number of nodes can be flexibly adjusted based on the actual length of each region and the requirement of computational accuracy. Both the axial and the radial heat conductance are included at each node. Particularly, the heat transportation of the liquid backflow in the wick and evaporation or condensation between the wick and the vapor space are contained to realize the simulation of heat pipe operations as real as possible. Meanwhile, the gravity term is added to the flow equations to preliminarily analyze the operating characteristics under different angles of inclination. Particularly, if the fluid flow, evaporation, condensation, and heat leakage were all ignored, this model would degenerate into the network model. It should be mentioned that this model cannot be used for the transient calculation on heat pipe startups because the melting and redistribution of the working medium are not included in this model.

To simplify the modeling difficulty, there are some assumptions:

1) Heat conduction is two-dimensional;  
2) Vapor flow is a one-dimensional, compressible, and adiabatic flow;

|             |    |          | Evaporator |         |
|-------------|----|----------|------------|---------|
| Vapor Space |    | Tive ami |            | Tre     |
| Wic         |    |          |            |         |
|             | Q, |          |            | Q() (0) |

| Adiabatic | Condenser |
|-----------|-----------|
| •         |           |

|        | Twe    |
|--------|--------|
|        | ope    |
|        | (+2)   |
| Tip hi | Tophor |

<span id="page-3-0"></span>FIGURE 3 | Schematic diagram of the improved heat pipe model.

3) Vapor is treated as a compressible ideal gas;  
4) Liquid in the wick is incompressible, and the wick volume is constant;  
5) Gravity does not cause the redistribution of the working medium;  
6) The temperature at the vapor–liquid interface is always the saturated temperature.

Actually, when the working medium is completely melted, there will be an accumulation of the working medium caused by gravity. The redistribution of the working medium may affect the operation of the heat pipe. Further studies will be executed to discuss the effect of gravity.

In this model, there are radial thermal resistance, axial thermal resistance, and convective thermal resistance. They are defined as follows:

Radial thermal resistance :  $R _ { ( 0 r } = \frac { \ln ( r _ { o u t } f _ { i m } ) } { 2 \pi c _ { c o t } T _ { i m } }$ , (1)

Axial thermal resistance : R(i)a - (j) π r2 − r2 ki ,

Convectivethermal resistance :  $R _ { ( 0 f } = \frac { L } { 2 \pi r _ { o u t } L _ { ( k ) } \lambda _ { ( 0 ) } }$ . (3)

## 2.2.1 Modeling in the Wall Region

Along the axial direction, the wall is divided into three regions. The Neumann boundary condition is set on the boundary surface of the evaporator. There can be different heating powers for each node. The conservation equation can be written as follows:

Radial Direction Control Volume in Wall • pa  $R _ { i n }$ 

## Control Volume in Insulating Layer

<span id="page-3-1"></span>FIGURE 4 | Contact heat transfer between the wall and insulating layer.

ρ(i)peC(i)pe dT(i)pe dt - Q(i)in + T(i−1)pe − T(i)pe R(i−1)a − T(i)pe − T(i+1)pe R(i)a − T(i)pe − T(i)we  $\overline { R _ { ( i + 1 ) r } + R _ { ( i + 2 ) r } } \cdot$ 

(4)

As for the wall region in the adiabatic section, there is heat (2) conduction between the wall and the insulating layer. Thermal contact resistance between two regions is ignored.

ρ(i)paC(i)pa dT(i)pa dt - T(i−1)pa − T(i)pa R + R+ R T(i)wa − T(i)pa

− T(i)pa − T(i+1)pa R − T(i)pa − T(i)in RR . (5)

Actually, if it is needed to consider the contact conductance, adding the thermal contact resistance on the radial heat transfer path between two regions is feasible (Figure 4). The thermal contact resistance can be obtained through empirical relations or

Vapor Space

|                 | Evaporation/Condensation      |                 |
|-----------------|-------------------------------|-----------------|
| Heat Conduction |                               | Heat Conduction |
|                 | 1                             |                 |
| -- Backflow     | Control Volume in Wick Region | - Backflow      |
| Axial Radial    | Heat Conduction               |                 |
| Wall            |                               |                 |

<span id="page-4-0"></span>FIGURE 5 | Heat transfer process in the wick.

contact heat transfer models (Song and Yovanovich, 1988) (Kumar and Ramamurthi, 2001).

Qradial - Tpa − Tin Rpr + Rin + Rgap .

(6)

On the condenser wall surface, the Robin boundary condition

is adopted as follows:

ρ(i)pcC(i)pc dT(i)pc dt - T(i−1)pc − T(i)pc R(i−1)a + R(i+1)r + R(i+2)r T(i)wc − T(i)pc

− T(i)pc − T(i+1)pc − T(i)pc − T(i)f . (7)

For the surface temperature of the wall, the continuous heat flow criterion is used for deducing the temperature:

Q(i)in - A(i)pek(i)pe T(i) − T(i)pe Thick(i) , (8) T(i)pc − T(i)f - T(i)pc − T(i+1)pc .

<span id="page-4-3"></span><span id="page-4-2"></span>Thus, the surface temperature can be obtained as follows:

| T(i) - T(i)pe + A(i)k(i) Q(i)in Thick(i),               | (10) |
|---------------------------------------------------------|------|
| T(i+1)pc - T(i)pc − T(i)pc R(i)r + − R(i)f T(i)f R(i)r. | (11) |

## 2.2.2 Modeling in the Insulating Layer

Similarly, the temperature nodes in this region can be increased or decreased based on the calculation requirement. Conservation equations can be obtained as follows:

ρ(i)inC(i)in dT(i)in dt - T(i−1)in − T(i)in R + R+ R T(i)pa − T(i)in − T(i)in − T(i+1)in − T(i)in − T(i+j)in . (12) R(i)in

## 2.2.3 Modeling in the Wick Region

## 2.2.3.1 Temperature Equations

Heat transfer in the wick is shown in Figure 5. It includes evaporation/condensation, radial heat conduction, axial heat conduction, and heat transport of the working medium backflow. Evaporation/condensation between the vapor space and the wick can be expressed, as shown in Figure 6. According to the assumptions (2) and (6), the vapor temperature is considered to be equal to the vapor–liquid interface temperature.

| Tv - Tf,                       | (13) |
|--------------------------------|------|
| Qevap/cond - Ti − Tf - Ti − Tv | (14) |

Heat transfer by evaporation/condensation can be obtained as follows:

The mass flow rate can also be obtained as follows:

| Evaporator : Qevap - T(i)we R − T(i)ve ,              | (15) |
|-------------------------------------------------------|------|
| Adiabatic section : Qadia - T(i)va − T(i)wa , R(i+1)r | (16) |
| Condenser : Qcond - T(i)vc R − T(i)wc                 | (17) |

| Evaporator : qevap - RhT T(i)we − T(i)ve ,      | (18) |
|---------------------------------------------------|------|
| Adiabatic section : qadia - RhT (i)va − (i)wa , | (19) |
| Condenser : qcond - RhT T(i)vc − T(i)wc         | (20) |

According to the assumption (4), the backflow rate in the wick

core can be obtained as follows:

(9) q(i)ml -  j-i+1 12 q(j)v,  q(j)v < 0 evaporation, q(j)v > 0 condensation. (21)

Control Volume in Vapor Space

Evaporation/Condensation

R leat Conduction

## Control Volume in Wick Region

<span id="page-4-1"></span>FIGURE 6 | Evaporation/condensation between the wick and the vapor space.

Therefore, the energy equation can be summarized as follows:

paine - Time - Time - Time Te a hi

 $- q _ { ( i - 1 ) m l } h _ { ( i - 1 ) l } .$  (22)

## 2.2.3.2 Flow Equations

<span id="page-5-0"></span>The wick is regarded as a porous structure. The porous medium model is used for describing the flow of the working medium. In addition, the gravity term is added in the equation as follows:

$$\rho g + \nabla P = - \frac { \mu } { K } u .$$

<span id="page-5-1"></span>Definition of the liquid flow rate is

$$q _ { m l } = \rho _ f \varepsilon \pi \left ( r _ { o u t } ^ 2 - r _ { i n } ^ 2 \right ) u . \quad ( 2 4 )$$

Combining Eq. 23 with Eq. 24 and integrating on length  $L _ { e f f }$  we obtain the following equation:

$$\frac { \mu L _ { e f f } } { K \rho _ f } \frac { 1 } { \varepsilon \pi ( r _ { e a d } - r _ { i n } ^ 2 ) } q _ { m l } = P _ 1 - P _ 2 + \rho _ f g L _ { e f f } s i n 0 . \quad ( 2 5 )$$

$$V _ { ( 0 ) } \frac { d \rho _ { ( 0 ) } } { d t } = q _ { ( 0 ) \nu } + q _ { ( 1 - 1 ) m e } - q _ { ( 0 ) m ^ v } . \quad ( 3 1 )$$

<span id="page-5-5"></span>

## In other words,

$$P _ 2 - P _ 1 = \nabla P = \frac { \mu L _ { e f f } } { K \rho _ f } \frac { 1 } { \varepsilon \pi ( r _ { o u t } ^ 2 - r _ { i n } ^ 2 ) } q _ { i n l } - \rho _ f g L _ { e f f } ^ 2 / s \eta 0 . \quad ( 2 6 )$$

The permeability parameter K can be estimated using the following empirical correlation.

$$K$$

$$K = \frac { d r _ 1 ^ 2 e ^ 2 } { 1 5 0 ( 1 - \epsilon ) ^ 2 } . \quad ( 2 7 )$$

Therefore, the pressure drop caused by the flow in the wick can be solved when the flow rate is known.

## 2.2.3.3 Physical Parameter Calculation in the Wick

The wick is composed of a porous structure and liquefied working medium. In this model, two different materials are regarded as the equivalent material. The physical parameters such as density, specific heat capacity, and thermal conductivity coefficient can be calculated by the following formula (Bowman, 1991):

$$\rho _ { e q u } = \varepsilon \rho _ f + ( 1 - \varepsilon ) \rho _ w ,$$

$$C _ { c q u } = \varepsilon C _ f + ( 1 - \varepsilon ) C _ w ,$$

-

## 2.2.4 Modeling in the Vapor Space

## 2.2.4.1 Vapor Density Equations

<span id="page-5-2"></span>In the vapor space, there are evaporation, condensation, and vapor flow. Using the law of conservation of mass, the vapor density equation can be obtained as follows:

## 2.2.4.2 Vapor Pressure Equations

Based on the assumption (2), the relation between pressure and density can be obtained by the following equation:

$$\frac { \partial P _ r } { \partial p _ r } = \gamma R _ { g l } T _ { v } . \quad ( 3 2 )$$

So

<span id="page-5-3"></span>Taking this correlation into Eq. 31, the vapor pressure (23) equation can be obtained:

## 2.2.4.3 Vapor Temperature Equations

Similarly, according to the assumptions, the relationship between the pressure and temperature can be obtained:

$$\frac { \gamma } { \gamma - 1 } \frac { P _ v } { T _ v } \frac { d T _ v } { q } = \frac { d P _ v } { d t } . \quad ( 3 5 )
\overline { d t }$$

Combined with Eq. 34, the vapor temperature equation can be written as follows:

( ).)

## 2.2.4.4 Vapor Flow Equations

For the vapor flow in the vapor space, it is assumed to be a one-dimensional, unsteady, and compressible laminar flow. In the N-S equation, it contains the time term, gravity axial term, convective transport term, surface friction term, and pressure gradient term. It can be seen as follows (Bowman, 1991):

$$\frac { \partial ( \alpha u ) } { \partial t } = \rho g s i n \theta - \frac { \partial ( \rho u ^ 2 ) } { \partial x } - \frac { 2 \tau _ { w } } { R } - \frac { \partial P } { \partial x } . \quad ( 3 7 )$$

<span id="page-5-4"></span>(28) Integrating this equation on length  $L _ { v }$ , it can be concluded as (20) follows:

- P2

(5) (S), %

(38)

Appling Eq. 38 into the calculation of the working medium flow in the vapor space, we obtain the following equation:

A Vapor Space

Interfa Liquid Spa

## Pumping head of screen wick

<span id="page-6-0"></span>FIGURE 7 | Pumping head of the capillarity.

| B | Vapor Space |
|---|-------------|
|---|-------------|

| Pi           |              |
|--------------|--------------|
| Liquid Space | Liquid Space |

L(i)v πr2 in dq(i)mv dt -− 8μL(i)v ρ(i)vπr4 in q(i)mv + ρ(i)vπ2r4 1 in q2 (i)in − 1 ρ(i+1)vπ2r4 in q2 (i)out  $+ P _ { ( i ) v } - P _ { ( i + 1 ) v } + \rho _ { ( i ) v } g L _ { ( i ) v } s i n \theta .$ 

## 2.3 Judgment of the Capillary Limit

At the vapor–liquid interface between the wick and vapor space, the concave vapor–liquid surface can form the pumping head of the capillarity (Figure 7). The pumping head acts as the power of the stable flow. When the heat absorption of the evaporator exceeds a certain limitation, the liquid returned by the pumping head cannot meet the required flow rate of evaporation, and the temperature in the evaporator will rise rapidly as a consequence of drying up in the wick. The heat pipe may be damaged.

The maximum pumping head of the capillarity provided by the heat pipe is as follows:

Pv − Pl - 2σ rc . (40)

<span id="page-6-1"></span>To ensure that the heat pipe is always below the capillary limit, the following relation needs to be met:

2σ rc ≥  i-1 11 P(i)v +  j-1 11 P(j)l + L ρl gsinθdl − L ρvgsinθdl. (41)

According to Eqs. 26,34, the pressure drop on each flow path can be calculated. When the angle of inclination is known, Eq. 41 can be adopted to judge whether the heat pipe reaches the capillary limit.

## 2.4 Numerical Algorithm of the Improved

## Model

The presented heat pipe model can be expressed as follows:

## Pumping head of groove wick

<span id="page-6-2"></span>

TABLE 1 | Basic description of a copper-water heat pipe (Huang et al., 1993)

|      | Description                                      | Value  |
|------|--------------------------------------------------|--------|
|      | Length of the evaporator (mm)                    | 600.0  |
| (39) | Length of the adiabatic section (mm)             | 90.0   |
|      | Length of the condenser (mm)                     | 200.0  |
|      | Outer diameter of the heat pipe (mm)             | 19.1   |
|      | Inner diameter of the vapor space (mm)           | 17.3   |
|      | Wall thickness (mm)                              | 0.15   |
|      | Wick thickness (mm)                              | 0.75   |
|      | Effective porosity of the wick                   | 0.5    |
|      | Initial temperature (K)                          | 296.3  |
|      | Inlet coolant temperature in secondary (K)       | 294.5  |
|      | Convective coefficient in secondary (W/(m2 · K)) | 1800.0 |
|      | Mass flow rate in secondary (g/s)                | 11.33  |
|      | Electric power (W)                               | 575.0  |
|      | Efficient power (W)                              | 443.0  |
|      | Leakage power (W)                                | 132.0  |

⎧⎪⎨ dY dt - f(t, Y) ⎪⎩ Y(t0) - Y0 . (42)

Unknown variables including the temperature, density, pressure, and flow rate can be calculated as follows:

Y - T(i)pe,T(i)pa,T(i)pc,T(i)we,T(i)wa,T(i)wc,T(i)ve,T(i)va,T(i)vc,

$$\rho _ { ( i ) v e } , \rho _ { ( j ) v a } , \rho _ { ( i ) v _ i } P _ { ( i ) v e } , P _ { ( i ) v a } , P _ { ( i ) v a } , P _ { ( i ) v , d } ( j ) m v ^ { \beta } T _ { ( k ) i n } \Big ] . \quad ( 4 3 )$$

Methods for solving this type of differential equation can be the Euler algorithm, Runge–Kutta algorithm, linear multistep method, and so on. In this study, the implicit Runge–Kutta algorithm is used. The basic solving process of this algorithm is as follows:

500

00 000 Time (second) 1500 2000 350

<span id="page-7-0"></span>FIGURE 8 | Original data of effective power (Tournier and El-Genk,

1994).

<span id="page-7-1"></span>FIGURE 9 | Fitted curve of effective power.

• T[38]

The [38]

T(38)

T. [38]

 $Y _ { n + 1 } = Y _ n + h \sum _ { i = 1 } ^ { n - n } b _ i k _ i$   $k _ { i j } = f \left ( t _ n + \tau / h , Y _ n + h \sum _ { j = 1 } ^ n a _ { i j } k _ j \right ) i = 1 , 2 , \cdots m ^ 2$  (44)

here,  $t _ n = t _ 0 + n h ( n = 0 , 1 , \dots )$ ,  $h$  is the transient time step,  $b =$   $[ b _ 1 , b _ 2 , \cdots b _ m ]$  is the weight coefficient vector,  $\tau = [ \tau _ 1 , \tau _ 2 , \cdots \tau _ m ]$  is the node coefficient vector, and a -  $[ a _ { 1 1 } , a _ { 1 2 } , \cdots a _ { 1 m } , a _ { 2 1 } , a _ { 2 2 } , \cdots a _ { 2 m } , \cdots a _ { m m } ]$  is the coefficient matrix.

## 3 MODEL VALIDATION

To verify the correctness of this model, experimental results of a copper-water heat pipe (Tournier and El-Genk, 1994)(Huang et al., 1993) are chosen. The description of this heat pipe is shown in Table.1.

In calculation, the effective power is regarded as the real power in the evaporator. It is assumed that the heat pipe system is well insulated, and there is no heat leakage. For the evaporator, heat source distribution is assumed to be uniform. For the condenser, the convective coefficient is constant, and the fluid temperature at the corresponding node is calculated according to the law of conservation of energy.

T(i)f -  j-1 i−1 ⎛⎝ R(j)pc + R(j)f T(j)pc − T(j)f ⎞⎠Cf + T1f i - 1, 2, 3, 4 . (45)

The model predictions are compared with the experimental results of Huang et al. (1993) and the calculated results using the proposed heat pipe transient analysis model (HPTAM) of Tournier and El-Genk (1994) for horizontal water heat pipes (Figure 8). Based on the experimental data, the variation of effective power in the evaporator is fitted linearly, and the fitting

1500 2000 Time (s)

<span id="page-7-2"></span>FIGURE 10 | Comparison with experimental results.

350

z

|                         | • WALL (MEASURED) • VAPOR (MEASURED) |      |      |
|-------------------------|--------------------------------------|------|------|
| WALL (CALCULATED)       |                                      |      |      |
| VAPOR (CAL ATED         |                                      |      |      |
| 310                     | (c) STEADY-STATE                     |      |      |
|                         | 0.18 0.36 0.54                       | 0.72 | 0.90 |
| PIPE AXIAL POSITION (m) |                                      |      |      |

<span id="page-7-3"></span>FIGURE 11 | Temperature distribution in the steady state (Tournier and El-Genk, 1994).

330

| 350                |      | Wall • Wall [38] | Vapor • Vapor [38] |      |      |
|--------------------|------|------------------|--------------------|------|------|
| 340                |      |                  |                    |      |      |
| 320                |      |                  |                    |      |      |
| 310 0.00           | 0.18 | 0.36             | 0.54               | 0.72 | 0.90 |
| Axial Position (m) |      |                  |                    |      |      |

<span id="page-8-0"></span>FIGURE 12 | Calculated temperature distribution in the steady state.

| 1180 |
|------|
| 117  |

<span id="page-8-1"></span>

TABLE 2 | Parameter description of a sodium heat pipe.

| Description                                                 | Value                 |
|-------------------------------------------------------------|-----------------------|
| Length of the evaporator (mm)                               | 300.0                 |
| Length of the adiabatic section (mm)                        | 200.0                 |
| Length of the condenser (mm)                                | 500.0                 |
| Outer diameter of the heat pipe (mm)                        | 25.0                  |
| Inner diameter of the vapor space (mm)                      | 19.0                  |
| Wall thickness (mm)                                         | 2.0                   |
| Wick thickness (mm)                                         | 1.0                   |
| Thickness of the insulating layer (mm)                      | 70.0                  |
| Wick porosity                                               | 0.96                  |
| Wick structure                                              | Screen wick           |
| Wick grain radius (mm)                                      | 0.01                  |
| Wall material                                               | 316-L stainless steel |
| Wick material                                               | 316-L stainless steel |
| Working medium                                              | Sodium                |
| Density of the insulating layer (kg/m3)                     | 230.0                 |
| Heat capacity of the insulating layer (J/(kg · K))          | 900.0                 |
| Thermal conductivity of the insulating layer (W/(m · K))    | 0.1                   |
| Absorbed power (W)                                          | 3,000.0               |
| Coolant temperature in secondary (K)                        | 650.0                 |
| Convective coefficient in secondary (W/(m2 · K))            | 152.7                 |
| Environment temperature (K)                                 | 300.0                 |
| Convective coefficient in the insulating layer (W/(m2 · K)) | 20.0                  |

Temperature Nodes

<span id="page-8-2"></span>

FIGURE 13 | Temperature distribution along heat transport path.

formula is used for describing the real change of the heating power in the model (Figure 9).

In this model, each region contains multiple temperature nodes. The arithmetic mean value of the temperature nodes in the corresponding region is selected for the comparison between these results. Figure 10 shows the temperature variation of the heat pipe with time. The curve shows the calculated results using this model, and the scatter is the measuring results by experiment. From the figure, it can be found that the calculated results are in good agreement with the experimental results. Meanwhile, it can be seen that there is little difference between the vapor temperature in the evaporator and that in the condenser. For the water heat pipe, the temperature drop in the vapor space can indeed be ignored. Figures 11, 12 show the temperature

| aporator | Adiabatic | Condenser |
|----------|-----------|-----------|
|----------|-----------|-----------|

rture Nodes

<span id="page-8-3"></span>FIGURE 14 | Temperature distribution along the heat transport path.

distribution in a steady state. Benefiting from the capability of describing non-uniform cooling, this model can calculate the temperature rise on the wall surface of the condenser section, causing the rise of the wall temperature. As a consequence, the correctness of this model is validated.

## 4 CASE ANALYSIS

Four cases of standard operation, non-uniform heat transfer, heat leakage, and inclined operation are respectively carried out to analyze the operating characteristics of the heat pipe. They are

|      | Wick | - Steam Chamber   | – Network Model |    |     | Steam Chamber | – Wick         | Capillary |             |
|------|------|-------------------|-----------------|----|-----|---------------|----------------|-----------|-------------|
| 1163 |      |                   |                 |    | 115 |               |                |           |             |
| 1162 |      |                   |                 |    | 114 |               |                |           |             |
| 1161 |      |                   |                 |    |     |               |                |           |             |
| 116  |      |                   |                 |    |     |               |                |           |             |
| 1158 |      |                   |                 |    |     |               |                |           |             |
| 15   |      | Temperature Nodes |                 | 12 |     |               | Pressure Nodes |           | 10 11 12 13 |

<span id="page-9-0"></span>FIGURE 15 | Temperature distribution of the wall and the surface in the axial direction.

0.8 0.7 20

<span id="page-9-1"></span>

FIGURE 16 | Temperature distribution of the wick and the vapor space.

<span id="page-9-2"></span>FIGURE 17 | Mass flow rate in the vapor space.

also the situations that may occur during the operation of the heat pipe cooled reactor. A hypothetical high-temperature sodium heat pipe is taken as the research object. The basic description of this heat pipe is listed in Table 2. As for the physical parameters of sodium, such as density, heat capacity, thermal conductivity, enthalpy, and surface tension, they can be found in the report published by the Argonne National Laboratory (Fink and Leibowitz, 1995).

## 4.1 Case With Standard Operation

In this case, it is assumed that the heat pipe is uniformly heated and uniformly cooled. The insulating layer is treated as natural convection with the environment. Figure 13 shows the

temperature distribution along the heat transport path. The arithmetic mean value of the corresponding region is chosen as the characteristic temperature. The surface temperature of the wall is calculated by Eqs. 10, 11 and considers this influence on the temperature distribution of the heat pipe. From Figure 13, it can be seen that the total temperature drop of this heat pipe is 31.7 K. The temperature drop in the evaporator is more obvious than that in the condenser. It is because the shorter length of the evaporator causes higher radial thermal resistance, and the higher thermal resistance leads to a larger temperature drop.

As shown in Figure 14, the temperature distribution in each region is generally uniform, and the temperature drop in the axial direction is mainly concentrated in the transition section between different regions. The wall temperature difference between the evaporator and the adiabatic section is 13.8 K, and the temperature difference between the adiabatic section and the condenser is 8.1 K. As for the surface temperature differences, they are 19.1 and 13.6 K.

Figure 15 shows the temperature distribution of the wick and the vapor space along the axial direction. The broken line represents the wick temperature distribution using the network model. In that model, the evaporation, condensation, and working medium backflow are all ignored, which means only axial heat conduction exists in the wick. Therefore, the calculated temperature distribution of the wick is linear. From Figure 15, it can be found that the results of the improved model are more reasonable. In the evaporator and condenser, there is always a temperature difference between the wick and vapor space due to the evaporation and condensation of the liquid medium. The wick temperature in the adiabatic section remains basically the same as that of the vapor space, with only a temperature difference of about 0.04 k. The reason is shown in Figure 5. Heat transfer modes in the wick include axial heat conduction, radial heat conduction, evaporation/condensation heat transfer, and heat transport of fluid backflow. In this case, the axial heat

| 1.175             |                   |                              | 116                    |                   |                |                                             |
|-------------------|-------------------|------------------------------|------------------------|-------------------|----------------|---------------------------------------------|
| 1.1               |                   | ase1 Case2 Case3 Case4 Case5 |                        |                   |                |                                             |
| Evaporator 21.165 |                   |                              | £ 1158.5 1158.0 1157.5 |                   |                | - Case 1 • - Case2 • - Case3 - Case4 -Case5 |
| 1.155             |                   | ondensor                     | 1157.0                 |                   |                |                                             |
| 1.1               |                   |                              | 1156.5                 |                   |                |                                             |
|                   | Te perature Nodes | 10 11 12                     |                        | Temperature Nodes | 6 8 9 10 11 12 |                                             |

<span id="page-10-1"></span>

FIGURE 18 | Pressure variation in circulation.

<span id="page-10-0"></span>

TABLE 3 | Description of a non-uniform heat transfer boundary condition.

<span id="page-10-2"></span>

FIGURE 19 | Wall temperature distribution in different cases (1).

|        | Q1in(W) | Q2in(W) | Q3in(W) | Q4in(W) | h1f(W/m2) | h2f(W/m2 · K) | h3f(W/m2 · K) | h4f(W/m2 · K) |
|--------|---------|---------|---------|---------|-----------|---------------|---------------|---------------|
| Case 1 | 900.0   | 800.0   | 700.0   | 600.0   | 152.7     | 152.7         | 152.7         | 152.7         |
| Case 2 | 600.0   | 700.0   | 800.0   | 900.0   | 152.7     | 152.7         | 152.7         | 152.7         |
| Case 3 | 650.0   | 850.0   | 850.0   | 650.0   | 152.7     | 152.7         | 152.7         | 152.7         |
| Case 4 | 750.0   | 750.0   | 750.0   | 750.0   | 122.7     | 142.7         | 162.7         | 182.7         |
| Case 5 | 900.0   | 800.0   | 700.0   | 600.0   | 122.7     | 142.7         | 162.7         | 182.7         |

conduction is not obvious. The radial heat conduction due to heat leakage and the working medium backflow causes a heat loss of the control volume. The heat release of condensation between the vapor space and wick can compensate for such heat loss to keep the temperature constant. Because the heat loss is not obvious, the condensing flow is small, causing only a small temperature difference between the wick and the vapor space. In addition, it can be found that the temperature difference in the vapor space is about 2.6 K due to the energy dissipation caused by high-speed flow and wall friction.

This model can also simulate the flow distribution and pressure variation during the flow circulation. In this case, it is assumed that the heat pipe is uniformly heated, and the vapor flow rate increases linearly along the axial direction (Figure 16). Because of the good insulation of the adiabatic section, the condensation in this area is negligible. When the vapor flows to the condenser, the flow rate decreases sharply because of the condensation. Figure 17 shows the pressure variation in flow circulation. Although the vapor density is lower, there is still a pressure drop of about 897.2 Pa in the vapor chamber due to the accelerated pressure drop and frictional pressure drop of the vapor flow. In the wick region, caused by the viscous flow in the porous medium, the pressure drop is about 6,159.1 Pa. Then, with the pumping head of capillarity, the pressure rises to maintain the stable flow.

## 4.2 Case With Non-Uniform Heating and Cooling

In a heat pipe cooled reactor, heating and cooling to a hightemperature heat pipe are always non-uniform. In this section, these effects on a heat pipe are preliminarily discussed. The steady-state performance of heat pipes under different boundary conditions is discussed. A detailed description of different cases is shown in Table 3.

Figure 18 shows the temperature distribution of the wall in different cases. From the figure, it can be seen that the nonuniform boundary condition does change the temperature distribution in the corresponding regions. The actual temperature distribution is determined by the specific boundary condition. In general, the higher the heating power, the higher will be the temperature. The more the cooling power, the lower temperature will be. Meanwhile, it can be found that non-uniform heating and non-uniform cooling both lead to a larger temperature difference in the heat pipe. The greater the non-uniformity is, the larger the temperature difference will be. In case 5, the total temperature difference is 33.76 K, which is up to 19.54% compared with the standard case.

Combining Figures 18, 19, it can be concluded that nonuniform heating does not affect the temperature distribution of the condenser and non-uniform cooling does not change the temperature distribution of the evaporator. It is because the non-

|                                                               | Evaporator | Adiabatic        | condenser    |
|---------------------------------------------------------------|------------|------------------|--------------|
| Steam Chamber                                                 |            |                  |              |
| Wick Wall                                                     |            |                  |              |
| Heat Abs                                                      |            | Insulating Layer | Heat Release |
|                                                               |            | Heat Leakage     |              |
| FIGURE 20   Vapor temperature distribution in different cases |            |                  |              |

<span id="page-11-0"></span>uniformity of heating or cooling does not obviously change the vapor temperature in the vapor space. For the heat transport between the evaporator and condenser, it is achieved through flow heat transfer of the vapor. The high-speed flow of the vapor can effectively eliminate the influence of non-uniform heat transfer on the operation of the heat pipe.

## 4.3 Case With Heat Leakage

In a heat pipe cooled reactor, because of the large number of heat pipes used, heat leakage through the insulating layer will be regarded as an important part of the system’s heat dissipation. In this section, the operating characteristics of heat pipes under different heat leakage conditions are preliminarily analyzed. Because of the heat convection between the insulating layer

and the environment, obvious condensation between the vapor space and the wick will exist. The latent heat released by condensation will be transferred to the environment through radial heat conduction (Figure 20).

In the calculations, the thermal conductivity of the insulating layer is modified to  $3 W / ( m \cdot K )$  (case 6),  $6 W / ( m \cdot K )$  (case 7),

and 12W/(m · K) (case 8), respectively. Other parameters remain unchanged.

Figure 21 shows the temperature distribution of the wall in cases of high heat leakage. When heat leakage increases, the operating temperature decreases obviously. Compared with Figure 14, the increase in heat leakage leads to a temperature decrease from about 1160 to 970 K (case 8). Moreover, the heat leakage causes an obvious temperature gradient between the

<span id="page-11-1"></span>

|                   | 11 | 12 |
|-------------------|----|----|
| Temperature Nodes |    |    |

|           | se8        |  |           |
|-----------|------------|--|-----------|
| 0.8       |            |  |           |
| 0.7       |            |  |           |
|           | Evaporator |  | Condenser |
| 0.6       |            |  |           |
| § 0.5     |            |  |           |
| Adiabatic |            |  |           |

Cooling

$$\pi / 2$$

## Gravity

Flow Node

<span id="page-12-0"></span>FIGURE 22 | Wall temperature distribution in different cases (2).

<span id="page-12-1"></span>FIGURE 23 | Mass flow rate in the vapor space.

evaporator and the adiabatic section. Because of the poor insulation of the adiabatic section, it can be regarded as the “cold” source and the evaporator is the “heat” source. Therefore, the axial heat conduction causing a significant temperature gradient in the axial direction becomes non-negligible. As for heat conduction between the adiabatic section and the condenser, the temperature difference is inconspicuous because the heat transferred from the evaporator is mainly lost to the environment through the insulating layer rather than to the condenser, leading to a small temperature gradient. If the thermal conductivity of the insulating layer is high enough, the surface temperature in the adiabatic section will be even lower than that of the condenser, resulting in the reverse heat conduction from the condenser to the adiabatic section (cases 7 and 8).

From Figure 22, it can be found that because of the heat leakage, more condensation occurs in the adiabatic section, leading to the decrease of vapor flow in the condenser. The reduction of heat transfer in the condenser is the root cause of the temperature drop of the heat pipe. From these results, it can be

concluded that it is essential to keep the heat preservation performance of the heat pipe system.

## 4.4 Case With Inclined Operation

For mobile power stations such as the eVinci reactor, an inclined operation may occur (Figure 23). In this section, the working medium flow and temperature distribution at different inclined angles are simulated, and the capillary limit of the heat pipe is judged.

From Table 4, the influence of gravity on the flow mainly shows in the pressure drop in the wick, but the influence on the vapor flow is not obvious. It is because the working medium in the wick is a high-density liquid, and the density of the vapor in the vapor space is low enough. When the angle is positive, gravity provides the effective pressure head for the flow, reducing the total pressure drop. The larger the inclination angle of the heat pipe, the more effective the pressure head is provided by gravity. Particularly, when the angle is 90+, the pressure drop in the wick is less than that in the vapor space. However, when the angle is negative, the working medium has to overcome the influence of gravity. According to the calculation, when the inclination angle is −30° , the total pressure drop of the working medium exceeds the pumping head of the

<span id="page-12-2"></span>

TABLE 4 | Pressure drop and heat transfer of a heat pipe at different inclined angles.

| angle (+) | SteamP (Pa) | LiquidP (Pa) | TotalP (Pa) | Wall temperature in evaporator +(K) | Wall temperature in condensor +(K) | Capillary limit |
|-----------|--------------|---------------|--------------|-------------------------------------|------------------------------------|-----------------|
| 0         | 896.678      | 8,422.472     | 9,319.150    | 1,171.545                           | 1,149.754                          | NO              |
| 15        | 897.483      | 6,434.366     | 7,331.849    | 1,171.402                           | 1,149.611                          | NO              |
| 30        | 898.141      | 4,529.731     | 5,427.872    | 1,171.403                           | 1,149.611                          | NO              |
| 45        | 898.702      | 2,993.146     | 3,891.848    | 1,171.404                           | 1,149.610                          | NO              |
| 60        | 899.139      | 1773.228      | 2,672.367    | 1,171.404                           | 1,149.610                          | NO              |
| 75        | 899.412      | 1,006.355     | 1905.767     | 1,171.405                           | 1,149.609                          | NO              |
| 90        | 899.505      | 744.789       | 1,644.294    | 1,171.405                           | 1,149.609                          | NO              |
| -15       | 896.070      | 10,407.946    | 11,304.016   | 1,171.401                           | 1,149.613                          | NO              |
| −30a      | NULL         | NULL          | NULL         | NULL                                | NULL                               | YES             |

capillary, and the capillary limit occurs. It should be mentioned that the model is built on the assumption that gravity does not cause the redistribution of the working medium. In fact, this assumption may not be believable at a large inclined angle. When the inclined angle is large enough, the working medium will accumulate at the lower region, resulting in the increase of the working medium in the evaporator and a change in the vapor–liquid interface shape, affecting the actual heat transfer of the heat pipe.

## 5 CONCLUSION

The accurate calculation of heat pipes will affect the reliability of the analysis results of the heat pipe cooled reactor system. Based on the network method, an improved model is proposed. It can calculate more realistic temperature distributions and obtain information on fluid flow and pressure distribution.

<span id="page-13-17"></span><span id="page-13-15"></span><span id="page-13-14"></span><span id="page-13-13"></span><span id="page-13-10"></span><span id="page-13-9"></span><span id="page-13-8"></span><span id="page-13-7"></span><span id="page-13-2"></span>For the high-temperature sodium heat pipe of 1.0 m length, based on the analysis, it can be concluded that non-uniform heating and cooling can change the temperature distribution of the heat pipe. The greater the non-uniformity is, the larger the temperature difference will be. When the heat leakage is obvious, it will not only reduce the operating temperature but also lead to a large temperature gradient between the evaporator and the adiabatic section. As for the gravity term, the influence on the flow depends on the inclination degree. When the angle is positive, gravity will provide an effective pressure head for the flow. When the angle is negative, the fluid needs to overcome its influence. When the inclination angle exceeds −30°, the heat pipe may reach the capillary limitation, and it may be damaged.

It should be highlighted that gravity may lead to the redistribution of the working medium in the heat pipe, which is ignored in this model. In the future, numerical analyses and experimental investigations of gravity effects on heat pipes will be carried out. Coupling simulation with the reactor core will also be investigated.

## DATA AVAILABILITY STATEMENT

The original contributions presented in the study are included in the article/Supplementary Material, further inquiries can be directed to the corresponding author.

## AUTHOR CONTRIBUTIONS

YG and ZL contributed to the conception and design of this study. ZS performed the statistical analysis. All authors contributed to the writing of the manuscript.

## FUNDING

<span id="page-13-19"></span><span id="page-13-18"></span><span id="page-13-16"></span><span id="page-13-12"></span><span id="page-13-11"></span><span id="page-13-6"></span><span id="page-13-5"></span><span id="page-13-4"></span><span id="page-13-3"></span><span id="page-13-1"></span><span id="page-13-0"></span>This research was funded by the National Key Research and Development Project of China, (No. 2020YFB1901700), the Science Challenge Project (TZ2018001), Project 11775126/ 11775127 by the National Natural Science Foundation of China, and the Tsinghua University Initiative Scientific Research Program.

REFERENCES Alizadehdakhel, A., Rahimi, M., and Alsairafi, A. A. (2010). CFD Modeling of Flow and Heat Transfer in a Thermosyphon. Int. Commun. Heat Mass Transfer 37 (3), 312–318. doi:10.1016/j.icheatmasstransfer.2009.09.002 Annamalai, S., and Ramalingam, V. (2011). Experimental Investigation and CFD Analysis of a Air Cooled Condenser Heat Pipe. Therm. Sci. 15 (3), 759–772. doi:10.2298/tsci100331023a Boothaisong, S., Rittidech, S., Chompookham, T., Thongmoon, M., Ding, Y., and Li, Y. (2015). Three-dimensional Transient Mathematical Model to Predict the Heat Transfer Rate of a Heat Pipe[J]. Adv. Mech. Eng. 7 (2), 1687814014567811. doi:10.1177/1687814014567811 Bowman, W. J. (1991). Numerical Modeling of Heat-Pipe Transients.  
J. Thermophys. Heat transfer 5 (3), 374–379. doi:10.2514/3.273 Busse, C. A. (1973). Theory of the Ultimate Heat Transfer Limit of Cylindrical Heat Pipes. Int. J. Heat Mass Transfer 16 (1), 169–186. doi:10.1016/0017-9310(73) 90260-3 Cao, Y., and Faghri, A. (1993). A Numerical Analysis of High-Temperature Heat Pipe Startup from the Frozen State. J. Heat Transfer 115 (1), 247–254. doi:10. 1115/1.2910657 Cao, Y., and Faghri, A. (1993). Simulation of the Early Startup Period of High-Temperature Heat Pipes from the Frozen State by a Rarefied Vapor Self-Diffusion Model. J. Heat Transfer 115 (1), 239–246. doi:10.1115/1. 2910655 Cao, Y., and Faghri, A. (1991). Transient Two-Dimensional Compressible Analysis for High-Temperature Heat Pipes with Pulsed Heat Input. Numer. Heat Transfer, A: Appl. 18 (4), 483–502. doi:10.1080/10407789008944804 Cotter, T. P. (1965). Theory of Heat pipes[M]. Los Alamos Scientific Laboratory of the University of California. El-Genk, M. S., and Tournier, J. M. (2004). Conceptual Design of HP-STMCs Space Reactor Power System for 110 kWe[C]. AIP Conf. Proc. Am. Inst. Phys. 699 (1), 658–672. El-Genk, M. S., and Lianmin, H. (1993). An Experimental Investigation of the Transient Response of a Water Heat Pipe. Int. J. Heat Mass Transfer 36 (15), 3823–3830. doi:10.1063/1.1649628 Faghri, A. (1995). Heat pipe science and technology. Fuel Energy Abst. 36 (4), 285–285. doi:10.1016/0140-6701(95)95609-9 Faghri, A., and Harley, C. (1994). Transient Lumped Heat Pipe Analyses. Heat Recovery Syst. CHP 14 (4), 351–363. doi:10.1016/0890-4332(94)90039-6 Ferrandi, C., Iorizzo, F., Mameli, M., Zinna, S., and Marengo, M. (2013). Lumped Parameter Model of Sintered Heat Pipe: Transient Numerical Analysis and Validation. Appl. Therm. Eng. 50 (1), 1280–1290. doi:10.1016/j.applthermaleng. 2012.07.022 Fink, J. K., and Leibowitz, L. (1995). Thermodynamic and Transport Properties of Sodium Liquid and vapor[R]. United States: N. p., 1995. Web. doi:10.2172/ 94649 Huang, L., El-Genk, M. S., and Tournier, J. M. (1993). Transient Performance of an Inclined Water Heat Pipe with a Screen Wick[J]. ASME-PUBLICATIONS-HTD 236, 87. Kadak, A. C. (2017). A Comparison of Advanced Nuclear technologies[M]. Columbia University in the City of New York. Kim, B. H., and Peterson, G. P. (1995). Analysis of the Critical Weber Number at the Onset of Liquid Entrainment in Capillary-Driven Heat Pipes. Int. J. Heat mass transfer 38 (8), 1427–1442. doi:10.1016/0017-9310(94)00249-u Kumar, S. S., and Ramamurthi, K. (2001). Prediction of Thermal Contact Conductance in Vacuum Using Monte Carlo Simulation. J. Thermophys. Heat transfer 15 (1), 27–33. doi:10.2514/2.6592 Levy, E. K., and Chou, S. F. (1973). The Sonic Limit in Sodium Heat Pipes. Heat Transfer 95, 218–223. doi:10.1115/1.3450029

Lin, Z., Wang, S., Shirakashi, R., and Winston Zhang, L. (2013). Simulation of a Miniature Oscillating Heat Pipe in Bottom Heating Mode Using CFD with Unsteady Modeling. Int. J. Heat Mass Transfer 57 (2), 642–656. doi:10.1016/j. ijheatmasstransfer.2012.09.007 McClure, P., Poston, D., Rao, D., and Reid, R. (2015).Design of Megawatt Power Level Heat Pipe Reactors. Technical Report. Los Alamos, NM (United States): Los Alamos National Lab. LA-UR-15-28840. Poston, D. I., Gibson, M., and McClure, P. (2019). “Kilopower Reactors for Potential Space Exploration Missions[C],” in Proceeding of the Nuclear and Emerging Techologies for Space, May 2019 (American Nuclear Society Topical Meeting. ANS.). Poston, D. I. (2001). The Heatpipe-Operated Mars Exploration Reactor (HOMER) [C]. AIP Conf. Proc. Am. Inst. Phys. 552 (1), 797–804. doi:10.1063/1.1358010 Rice, J., and Faghri, A. (2007). Analysis of Screen Wick Heat Pipes, Including Capillary Dry- Out Limitations. J. Thermophys. Heat transfer 21 (3), 475–486. doi:10.2514/1.24809 Song, S., and Yovanovich, M. M. (1988). Relative Contact Pressure - Dependence on Surface Roughness and Vickers Microhardness. J. Thermophys. Heat transfer 2 (1), 43–47. doi:10.2514/3.60 Swartz, M. M., Byers, W. A., Lojek, J., and Blunt, R. (2021). “Westinghouse eVinci™ Heat Pipe Micro Reactor Technology Development[C],” in International Conference on Nuclear Engineering, October 2021 (American Society of Mechanical Engineers), 85246. V001T04A018. Tournier, J.-M., and El-Genk, M. S. (1994). A Heat Pipe Transient Analysis Model. Int. J. Heat Mass Transfer 37 (5), 753–762. doi:10.1016/0017-9310(94)90113-9 Tournier, J. M., and El-Genk, M. S. (1996). A Vapor Flow Model for Analysis of Liquid-Metal Heat Pipe Startup from a Frozen State. Int. J. Heat mass transfer 39 (18), 3767–3780. doi:10.1016/0017-9310(96)00066-x Xu, J. L., and Zhang, X. M. (2005). Start-up and Steady thermal Oscillation of a Pulsating Heat Pipe. Heat Mass. Transfer 41 (8), 685–694. doi:10.1007/s00231-004-0535-3 Yuan, Y., Shan, J., Zhang, B., Gou, J., Zhang, B., Lu, T., et al. (2016). Study on Startup Characteristics of Heat Pipe Cooled and AMTEC Conversion Space Reactor System. Prog. Nucl. Energ. 86, 18–30. doi:10.1016/j.pnucene.2015. 10.002 Yue, C., Zhang, Q., Zhai, Z., and Ling, L. (2018). CFD Simulation on the Heat Transfer and Flow Characteristics of a Microchannel Separate Heat Pipe under Different Filling Ratios. Appl. Therm. Eng. 139, 25–34. doi:10.1016/j. applthermaleng.2018.01.011 Zuo, Z. J., and Faghri, A. (1998). A Network Thermodynamic Analysis of the Heat Pipe. Int. J. Heat Mass Transfer 41 (11), 1473–1484. doi:10.1016/s0017- 9310(97)00220-2 Conflict of Interest: The authors declare that the research was conducted in the absence of any commercial or financial relationships that could be construed as a potential conflict of interest. The handling editor (FM) declared a past co-authorship with one of the authors (WV). Publisher’s Note: All claims expressed in this article are solely those of the authors and do not necessarily represent those of their affiliated organizations, or those of the publisher, the editors and the reviewers. Any product that may be evaluated in this article, or claim that may be made by its manufacturer, is not guaranteed or endorsed by the publisher. Copyright © 2022 Guo, Su, Li, Wang and Liu. This is an open-access article distributed under the terms of the Creative Commons Attribution License (CC BY). The use, distribution or reproduction in other forums is permitted, provided the original author(s) and the copyright owner(s) are credited and that the original publication in this journal is cited, in accordance with accepted academic practice. No use, distribution or reproduction is permitted which does not comply with these terms.

## NOMENCLATURE

| A area (m2)                                         |
|-----------------------------------------------------|
| C specific heat capacity (J/(kg · K))               |
| g acceleration of gravity (m/s2)                    |
| h specific enthalpy (J/kg)                          |
| k heat conductivity (W/(m · K))                     |
| K permeability                                      |
| L length (m)                                        |
| P pressure (Pa)                                     |
| q mass flow rate (kg/s)                             |
| Q heating power (W)                                 |
| r radius (m)                                        |
| R thermal resistance (K/W)                          |
| Rg gas constant (J/(kg · K))                        |
| T temperature (K)                                   |
| Thick thickness (m)                                 |
| u velocity (m/s)                                    |
| V volume (m3)                                       |
| ρ density (kg/m3)                                   |
| μ dynamic viscosity (Pa · m)                        |
| ε porosity                                          |
| λ convective heat transfer coefficient (W/(m2 · K)) |
| γ heat capacity ratio                               |
| Y variable vector                                   |
| b weight coefficient vector                         |
| \$\tau\$ node coefficient vector                    |
| a coefficient matrix                                |
| Subscripts                                          |

| pe wall region in the evaporator/radial direction (1)       |
|-------------------------------------------------------------|
| pr radial direction (2)                                     |
| pc wall region in the condenser/radial direction (3)        |
| we wick region in the evaporator/radial direction (4)       |
| wr radial direction (5)                                     |
| wc wick region in the condenser/radial direction (6)        |
| pa wall region in the adiabatic section/axial direction (1) |
| wa wick region in the adiabatic section/axial direction (2) |
| ve vapor space region in the evaporator                     |
| va vapor space region in the adiabatic section              |
| vc vapor space region in the condenser                      |
| in insulating layer/inner radius/heat absorption            |
| gap contact gap                                             |
| evap evaporationevaporator                                  |
| cond condensationcondenser                                  |
| mv mass flow rate of vapor                                  |
| ml mass flow rate of liquid                                 |
| out outer radius                                            |
| equ equivalent parameter                                    |
| eff effective parameter                                     |
| evap evaporationevaporator                                  |
| adia adiabatic section                                      |
| cond condensationcondenser                                  |
| f fluid                                                     |
| v vapor                                                     |
| w wick mesh                                                 |
| c capillary                                                 |